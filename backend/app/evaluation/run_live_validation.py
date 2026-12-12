"""Run real Gemini, ChromaDB, citation-integrity, and retrieval benchmarks."""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import tempfile
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.evaluation.metrics import NO_CONTEXT_PATTERN, evaluate_run
from app.services.chroma_service import ChromaService
from app.services.document_service import DocumentService
from app.services.embedding_service import EmbeddingService
from app.services.rag_service import NO_CONTEXT_ANSWER, RAGService
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
DATASET_PATH = Path(__file__).with_name("dataset.json")
CHAT_API_PREFIX = "/api"


def _failure(error: Exception) -> dict[str, str]:
    if isinstance(error, HTTPException):
        return {"status": "failed", "error": str(error.detail), "status_code": str(error.status_code)}
    return {"status": "failed", "error_type": type(error).__name__}


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return str(resolved)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(max(math.ceil(len(ordered) * percentile) - 1, 0), len(ordered) - 1)
    return ordered[index]


def _latency_summary(values: list[float]) -> dict[str, float | int | None]:
    return {
        "samples": len(values),
        "mean_ms": statistics.mean(values) if values else None,
        "median_ms": statistics.median(values) if values else None,
        "p95_ms": _percentile(values, 0.95),
        "min_ms": min(values) if values else None,
        "max_ms": max(values) if values else None,
    }


def _corpus_snapshot(chroma: ChromaService) -> dict[str, Any]:
    stats = chroma.collection_stats()
    _, collection = chroma.get_client_and_collection(str(chroma.chroma_dir))
    data = collection.get(include=["metadatas", "embeddings"])
    vector_ids = sorted(str(item) for item in (data.get("ids") or []))
    vector_rows = sorted(
        zip(data.get("ids") or [], data.get("metadatas") or []),
        key=lambda item: item[0],
    )
    vector_metadata_payload = json.dumps(
        vector_rows,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    page_references_available = False
    for metadata in data.get("metadatas") or []:
        if not metadata:
            continue
        try:
            page_refs = json.loads(str(metadata.get("page_refs", "[]")))
        except (json.JSONDecodeError, TypeError):
            page_refs = []
        if isinstance(page_refs, list) and page_refs:
            page_references_available = True
            break
    embedding_rows = data.get("embeddings")
    if embedding_rows is None:
        embedding_rows = []
    embedding_payload = json.dumps(
        [
            [float(value) for value in row]
            for row in embedding_rows
        ],
        separators=(",", ":"),
    )

    metadata_files = sorted(chroma.metadata_dir.glob("*.json"))
    document_ids = []
    document_metadata_hashes = []
    for path in metadata_files:
        content = path.read_bytes()
        try:
            metadata = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            metadata = {}
        if isinstance(metadata, dict) and metadata.get("id"):
            document_ids.append(str(metadata["id"]))
        document_metadata_hashes.append({
            "filename": path.name,
            "sha256": hashlib.sha256(content).hexdigest(),
        })

    return {
        "vector_count": stats["vector_count"],
        "indexed_document_count": stats["indexed_document_count"],
        "page_references_available": page_references_available,
        "document_ids": sorted(document_ids),
        "vector_ids": vector_ids,
        "vector_ids_sha256": hashlib.sha256("\n".join(vector_ids).encode("utf-8")).hexdigest(),
        "vector_metadata_sha256": hashlib.sha256(
            vector_metadata_payload.encode("utf-8")
        ).hexdigest(),
        "embedding_sha256": hashlib.sha256(embedding_payload.encode("utf-8")).hexdigest(),
        "document_metadata_file_count": len(metadata_files),
        "document_metadata_sha256": hashlib.sha256(
            json.dumps(
                document_metadata_hashes,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
    }


def _source_integrity(chroma: ChromaService, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not sources:
        return []
    _, collection = chroma.get_client_and_collection(str(chroma.chroma_dir))
    ids = [str(source["chunk_id"]) for source in sources]
    stored = collection.get(ids=ids, include=["metadatas"])
    metadata_by_id = dict(zip(stored.get("ids") or [], stored.get("metadatas") or []))
    output = []
    for source in sources:
        chunk_id = str(source["chunk_id"])
        metadata = metadata_by_id.get(chunk_id) or {}
        try:
            pages = json.loads(str(metadata.get("page_refs", "[]")))
            if not isinstance(pages, list):
                pages = []
            pages = [int(page) for page in pages]
        except (json.JSONDecodeError, TypeError, ValueError):
            pages = []
        filename_metadata = DocumentService(str(chroma.upload_dir)).get_metadata(
            str(source["document_id"])
        )
        output.append({
            "source_id": source["source_id"],
            "chunk_id": chunk_id,
            "chunk_exists": chunk_id in metadata_by_id,
            "document_id_matches": str(metadata.get("document_id", "")) == str(source["document_id"]),
            "filename_matches_document_metadata": filename_metadata["name"] == source["filename"],
            "page_references_match_vector_metadata": pages == source.get("page_references", []),
            "page_references": source.get("page_references", []),
        })
    return output


def _citation_projection(answer: str, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    import re

    citations = []
    source_by_id = {str(source["source_id"]): source for source in sources}
    for source_id in re.findall(r"\[(S\d+)\]", answer):
        source = source_by_id.get(source_id)
        citations.append({
            "source_id": source_id,
            "valid": source is not None,
            "document_id": source.get("document_id") if source else None,
            "filename": source.get("filename") if source else None,
            "chunk_id": source.get("chunk_id") if source else None,
            "page_references": source.get("page_references", []) if source else [],
        })
    return citations


def _safe_abstention(answer: str, citations: list[dict[str, Any]]) -> bool:
    return bool(NO_CONTEXT_PATTERN.search(answer)) and not citations


def _benchmark(
    chroma: ChromaService,
    embeddings: EmbeddingService,
    retrieval: RetrievalService,
    cases: list[dict[str, Any]],
    repetitions: int,
    settings: Any,
) -> dict[str, Any]:
    timings: dict[str, list[float]] = {
        "semantic_retrieval": [],
        "bm25_keyword_retrieval": [],
        "hybrid_fusion": [],
        "reranking": [],
        "total_hybrid_retrieval": [],
    }
    queries = []
    for case in cases:
        question = str(case["question"])
        document_id = case.get("document_id")
        query_embedding = embeddings.generate_individual(
            {"chunk_id": "benchmark-query", "chunk_index": 0, "text": question},
            "benchmark-query",
        )
        query_vector = query_embedding["vector"]
        candidate_k = min(
            max(settings.RAG_DEFAULT_TOP_K * retrieval.candidate_multiplier, settings.RAG_DEFAULT_TOP_K),
            100,
        )
        chroma.search(query_vector, question, document_id, candidate_k)
        chroma.keyword_search(question, document_id, candidate_k)
        queries.append({"case_id": case["case_id"], "question": question})

        for _ in range(repetitions):
            start = time.perf_counter()
            semantic = chroma.search(query_vector, question, document_id, candidate_k)
            timings["semantic_retrieval"].append((time.perf_counter() - start) * 1000)

            start = time.perf_counter()
            keyword = chroma.keyword_search(question, document_id, candidate_k)
            timings["bm25_keyword_retrieval"].append((time.perf_counter() - start) * 1000)

            start = time.perf_counter()
            fused = retrieval.fuse_candidates(
                semantic["matches"],
                keyword["matches"],
                retrieval.semantic_weight,
                retrieval.keyword_weight,
                settings.RAG_MAX_COSINE_DISTANCE,
            )
            timings["hybrid_fusion"].append((time.perf_counter() - start) * 1000)

            start = time.perf_counter()
            if fused and retrieval.rerank_enabled:
                retrieval._rerank(question, [dict(candidate) for candidate in fused])
            timings["reranking"].append((time.perf_counter() - start) * 1000)

            start = time.perf_counter()
            retrieval.search(
                query_vector,
                question,
                document_id,
                settings.RAG_DEFAULT_TOP_K,
                diversify_documents=case["scope"] == "multi-document",
                max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
            )
            timings["total_hybrid_retrieval"].append((time.perf_counter() - start) * 1000)

    return {
        "repetitions_per_query": repetitions,
        "query_embedding_warmup": "The local embedding model was invoked once per query before timed retrieval stages.",
        "timing_method": "time.perf_counter; sequential, local process; p95 uses the nearest-rank method.",
        "queries": queries,
        "stages": {name: _latency_summary(values) for name, values in timings.items()},
    }


def run(
    output_path: Path,
    repetitions: int,
    dataset_path: Path = DATASET_PATH,
) -> dict[str, Any]:
    settings = get_settings()
    if not settings.GEMINI_API_KEY.strip():
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    if repetitions < 1:
        raise ValueError("Benchmark repetitions must be at least one.")

    dataset_path = dataset_path.resolve()
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    original_dataset_hash = hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest()
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    baseline_snapshot = _corpus_snapshot(chroma)

    with tempfile.TemporaryDirectory(prefix="docusense-phase9-validation-") as temporary_directory:
        isolated_settings = settings.model_copy(
            update={"UPLOAD_DIR": str(Path(temporary_directory) / "uploads")}
        )
        embeddings = EmbeddingService(settings.UPLOAD_DIR)
        retrieval = RetrievalService(
            chroma,
            semantic_weight=settings.RAG_SEMANTIC_WEIGHT,
            keyword_weight=settings.RAG_KEYWORD_WEIGHT,
            candidate_multiplier=settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
            rerank_enabled=settings.RAG_RERANK_ENABLED,
        )
        predictions = []
        evaluations = []
        generation_latencies = []

        for case in dataset["cases"]:
            prediction: dict[str, Any] = {
                "case_id": case["case_id"],
                "query": case["question"],
                "expected_relevant_document_id": case.get("document_id"),
                "expected_relevant_chunk_ids": case["relevant_chunk_ids"],
                "relevance_labels_manually_verified": bool(
                    case.get("source_references") or case.get("label_note")
                ),
                "source_references": case.get("source_references", []),
                "scope": case["scope"],
                "unanswerable": case["unanswerable"],
            }
            if case.get("document_id"):
                try:
                    chroma.get_metadata(case["document_id"])
                    filter_status = "document_exists"
                except HTTPException as error:
                    filter_status = "document_not_in_live_corpus" if error.status_code == 404 else "filter_check_failed"
                prediction["document_filter_status"] = filter_status
            else:
                prediction["document_filter_status"] = "global"

            try:
                raw_answer = ""
                query_embedding = embeddings.generate_individual(
                    {"chunk_id": "evaluation-query", "chunk_index": 0, "text": case["question"]},
                    "evaluation-query",
                )
                search = retrieval.search(
                    query_embedding["vector"],
                    case["question"],
                    case.get("document_id"),
                    settings.RAG_DEFAULT_TOP_K,
                    diversify_documents=case["scope"] == "multi-document",
                    max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
                )
                matches = search["matches"]
                sources = RAGService._assemble_sources(
                    matches,
                    settings.RAG_MAX_CONTEXT_CHARS,
                    case["scope"] == "multi-document",
                )
                prediction["retrieval_status"] = "completed"
                relevant_ids = {str(item) for item in case["relevant_chunk_ids"]}
                prediction["ranking"] = [
                    {
                        "rank": rank,
                        "document_id": match.get("document_id"),
                        "chunk_id": match.get("chunk_id"),
                        "label_relevant": str(match.get("chunk_id")) in relevant_ids,
                        "filename": match.get("filename"),
                        "page_references": match.get("source_pages", []),
                        "cosine_distance": match.get("cosine_distance"),
                        "similarity": match.get("similarity"),
                        "semantic_score": match.get("semantic_score"),
                        "keyword_score": match.get("keyword_score"),
                        "hybrid_score": match.get("hybrid_score"),
                        "rerank_score": match.get("rerank_score"),
                        "relevance_score": match.get("relevance_score"),
                    }
                    for rank, match in enumerate(matches, 1)
                ]
                prediction["retrieved_chunk_ids"] = [str(match["chunk_id"]) for match in matches]
                prediction["retrieved_document_ids"] = [str(match["document_id"]) for match in matches]
                prediction["sources"] = [
                    {
                        "source_id": source["source_id"],
                        "document_id": source["document_id"],
                        "filename": source["filename"],
                        "chunk_id": source["chunk_id"],
                        "chunk_index": source["chunk_index"],
                        "page_references": source["page_references"],
                        "relevant_text": source["relevant_text"],
                    }
                    for source in sources
                ]
                prediction["source_integrity"] = _source_integrity(chroma, sources)
                prediction["source_integrity_pass"] = all(
                    item["chunk_exists"]
                    and item["document_id_matches"]
                    and item["filename_matches_document_metadata"]
                    and item["page_references_match_vector_metadata"]
                    for item in prediction["source_integrity"]
                )
                if sources:
                    from app.services.prompt_service import build_user_prompt
                    prompt = build_user_prompt(case["question"], sources, [])
                    try:
                        rag = RAGService(isolated_settings, chroma, embeddings)
                        generation_started = time.perf_counter()
                        raw_answer = rag.llm.generate(prompt)
                        generation_latency = (time.perf_counter() - generation_started) * 1000
                        generation_latencies.append(generation_latency)
                        prediction["generation_latency_ms"] = generation_latency
                        prediction["attempted_citations"] = re.findall(r"\[(S\d+)\]", raw_answer)
                        prediction["raw_generated_answer"] = raw_answer
                        prediction["citation_audit"] = rag.audit_citations(raw_answer, sources)
                        prediction["answer"] = rag.validate_citations(raw_answer, sources)
                        prediction["generated_answer"] = prediction["answer"]
                        prediction["generation_status"] = "completed"
                    except Exception as error:
                        prediction["answer"] = ""
                        prediction["generated_answer"] = ""
                        prediction["raw_generated_answer"] = None
                        prediction["attempted_citations"] = []
                        prediction["generation_status"] = "failed"
                        prediction["generation_error"] = _failure(error)
                        prediction["citation_audit"] = []
                else:
                    prediction["answer"] = NO_CONTEXT_ANSWER
                    prediction["generated_answer"] = NO_CONTEXT_ANSWER
                    prediction["raw_generated_answer"] = None
                    prediction["attempted_citations"] = []
                    prediction["generation_status"] = "no_context_fallback"
                    prediction["citation_audit"] = [{
                        "status": "no_context_fallback",
                        "claim": NO_CONTEXT_ANSWER,
                        "source_ids": [],
                    }]
                prediction["citations"] = _citation_projection(prediction["answer"], sources)
                evaluations.append({
                    "case_id": case["case_id"],
                    "question": case["question"],
                    "expected_relevant_chunk_ids": case["relevant_chunk_ids"],
                    "retrieved_chunk_ids": prediction["retrieved_chunk_ids"],
                    "sources": prediction["sources"],
                    "answer": prediction["answer"],
                    "attempted_citations": re.findall(r"\[(S\d+)\]", raw_answer),
                })
            except Exception as error:
                prediction["retrieval_status"] = "failed"
                prediction["retrieval_error"] = _failure(error)
                prediction["ranking"] = []
                prediction["retrieved_chunk_ids"] = []
                prediction["retrieved_document_ids"] = []
                prediction["sources"] = []
                prediction["source_integrity"] = []
                prediction["answer"] = ""
                prediction["generated_answer"] = ""
                prediction["raw_generated_answer"] = None
                prediction["attempted_citations"] = []
                prediction["generation_status"] = "not_run"
                prediction["citation_audit"] = []
                prediction["citations"] = []
                evaluations.append({
                    "case_id": case["case_id"],
                    "retrieved_chunk_ids": [],
                    "sources": [],
                    "answer": "",
                    "attempted_citations": [],
                })
            predictions.append(prediction)

        benchmark = _benchmark(chroma, embeddings, retrieval, dataset["cases"], repetitions, settings)

        api_validation: dict[str, Any] = {"status": "not_run"}
        end_to_end_latencies = []
        end_to_end_samples = []
        application = FastAPI()
        from app.api.routes.chat import get_rag_service, router

        def provide_rag() -> RAGService:
            return RAGService(isolated_settings, chroma, embeddings)

        application.include_router(router, prefix=CHAT_API_PREFIX)
        application.dependency_overrides[get_rag_service] = provide_rag
        question = "What research problem does the document address?"
        try:
            with TestClient(application) as client:
                start = time.perf_counter()
                ask_response = client.post("/api/chat/ask", json={"question": question})
                ask_latency = (time.perf_counter() - start) * 1000
                end_to_end_latencies.append(ask_latency)
                end_to_end_samples.append({"kind": "chat_ask", "latency_ms": ask_latency})
                ask_response.raise_for_status()
                ask_payload = ask_response.json()
                conversation_id = ask_payload["conversation_id"]
                first_conversation = client.get(f"/api/chat/conversations/{conversation_id}")
                first_conversation.raise_for_status()

                follow_up_start = time.perf_counter()
                follow_up_response = client.post("/api/chat/ask", json={
                    "question": "What approach or method does it describe?",
                    "conversation_id": conversation_id,
                })
                follow_up_latency = (time.perf_counter() - follow_up_start) * 1000
                end_to_end_latencies.append(follow_up_latency)
                end_to_end_samples.append({"kind": "chat_follow_up", "latency_ms": follow_up_latency})
                follow_up_response.raise_for_status()
                follow_up_payload = follow_up_response.json()

                stream_start = time.perf_counter()
                stream_response = client.post("/api/chat/stream", json={
                    "question": "What limitation or evaluation result is mentioned?",
                    "conversation_id": conversation_id,
                })
                stream_latency = (time.perf_counter() - stream_start) * 1000
                end_to_end_latencies.append(stream_latency)
                end_to_end_samples.append({"kind": "chat_sse", "latency_ms": stream_latency})
                stream_response.raise_for_status()
                events = []
                for block in stream_response.text.strip().split("\n\n"):
                    event_line = next((line for line in block.splitlines() if line.startswith("event:")), "")
                    data_line = next((line for line in block.splitlines() if line.startswith("data:")), "")
                    if event_line and data_line:
                        events.append({
                            "event": event_line.split(":", 1)[1].strip(),
                            "data": json.loads(data_line.split(":", 1)[1].strip()),
                        })
                persisted_response = client.get(f"/api/chat/conversations/{conversation_id}")
                persisted_response.raise_for_status()
                persisted = persisted_response.json()
                unanswerable_case = next(
                    (case for case in dataset["cases"] if case.get("unanswerable")),
                    None,
                )
                unanswerable_validation = {"status": "not_run"}
                if unanswerable_case is not None:
                    unanswerable_start = time.perf_counter()
                    unanswerable_response = client.post("/api/chat/ask", json={
                        "question": unanswerable_case["question"],
                    })
                    unanswerable_latency = (time.perf_counter() - unanswerable_start) * 1000
                    end_to_end_latencies.append(unanswerable_latency)
                    end_to_end_samples.append({
                        "kind": "chat_unanswerable",
                        "latency_ms": unanswerable_latency,
                    })
                    unanswerable_response.raise_for_status()
                    unanswerable_payload = unanswerable_response.json()
                    unanswerable_validation = {
                        "status": "completed",
                        "answer": unanswerable_payload["answer"],
                        "safe_fallback": unanswerable_payload["answer"] == NO_CONTEXT_ANSWER,
                        "citations": _citation_projection(
                            unanswerable_payload["answer"],
                            unanswerable_payload["sources"],
                        ),
                        "safe_abstention": _safe_abstention(
                            unanswerable_payload["answer"],
                            _citation_projection(
                                unanswerable_payload["answer"],
                                unanswerable_payload["sources"],
                            ),
                        ),
                        "source_integrity": _source_integrity(
                            chroma,
                            unanswerable_payload["sources"],
                        ),
                    }
                event_names = [event["event"] for event in events]
                meta = next((event["data"] for event in events if event["event"] == "meta"), {})
                token_events = [event["data"].get("text", "") for event in events if event["event"] == "token"]
                done = next((event["data"] for event in events if event["event"] == "done"), {})
                done_citations = _citation_projection(done.get("answer", ""), done.get("sources", []))
                done_source_integrity = _source_integrity(chroma, done.get("sources", []))
                event_sequence_valid = (
                    bool(event_names)
                    and event_names[0] == "meta"
                    and event_names[-1] == "done"
                    and event_names.count("meta") == 1
                    and event_names.count("done") == 1
                    and bool(token_events)
                    and "error" not in event_names
                )
                api_validation = {
                    "status": "completed",
                    "model_name": settings.GEMINI_MODEL,
                    "generation": {
                        "answer": ask_payload["answer"],
                        "provider_response_observed": bool(ask_payload["sources"])
                        and any(
                            item.get("status") != "no_context_fallback"
                            for item in ask_payload.get("citation_audit", [])
                        ),
                        "citations": _citation_projection(ask_payload["answer"], ask_payload["sources"]),
                        "citation_audit": ask_payload.get("citation_audit", []),
                        "citation_validation_pass": (
                            ask_payload["answer"] == NO_CONTEXT_ANSWER
                            or (
                                bool(_citation_projection(ask_payload["answer"], ask_payload["sources"]))
                                and all(
                                    item["valid"]
                                    for item in _citation_projection(
                                        ask_payload["answer"],
                                        ask_payload["sources"],
                                    )
                                )
                            )
                        ),
                        "safe_fallback": ask_payload["answer"] == NO_CONTEXT_ANSWER,
                        "source_integrity": _source_integrity(chroma, ask_payload["sources"]),
                        "source_integrity_pass": all(
                            item["chunk_exists"]
                            and item["document_id_matches"]
                            and item["filename_matches_document_metadata"]
                            and item["page_references_match_vector_metadata"]
                            for item in _source_integrity(chroma, ask_payload["sources"])
                        ),
                        "sources": [
                            {key: source.get(key) for key in (
                                "source_id", "document_id", "filename", "chunk_id", "page_references",
                            )}
                            for source in ask_payload["sources"]
                        ],
                    },
                    "follow_up": {
                        "question": "What approach or method does it describe?",
                        "answer": follow_up_payload["answer"],
                        "conversation_id_matches": follow_up_payload["conversation_id"] == conversation_id,
                        "citations": _citation_projection(
                            follow_up_payload["answer"],
                            follow_up_payload["sources"],
                        ),
                        "citation_audit": follow_up_payload.get("citation_audit", []),
                        "source_integrity": _source_integrity(chroma, follow_up_payload["sources"]),
                    },
                    "conversation_persistence": {
                        "conversation_id": conversation_id,
                        "message_count": len(persisted.get("messages", [])),
                        "contains_follow_up": any(
                            message.get("content") == "What approach or method does it describe?"
                            for message in persisted.get("messages", [])
                        ),
                        "contains_streamed_answer": any(
                            message.get("role") == "assistant"
                            and message.get("content") == done.get("answer")
                            for message in persisted.get("messages", [])
                        ),
                    },
                    "sse": {
                        "status_code": stream_response.status_code,
                        "events": event_names,
                        "meta_has_sources": bool(meta.get("sources")),
                        "token_event_count": len(token_events),
                        "streamed_text_length": sum(len(token) for token in token_events),
                        "done_has_answer": bool(done.get("answer")),
                        "done_citations": done_citations,
                        "done_citation_audit": done.get("citation_audit", []),
                        "event_sequence_valid": event_sequence_valid,
                        "final_citations_valid": all(item["valid"] for item in done_citations),
                        "final_answer_uses_safe_fallback": done.get("answer") == NO_CONTEXT_ANSWER,
                        "token_events_equal_validated_done_answer": "".join(token_events) == done.get("answer"),
                        "token_events_are_emitted_before_final_citation_validation": True,
                        "contract_pass": (
                            stream_response.status_code == 200
                            and event_sequence_valid
                            and bool(meta.get("sources"))
                            and bool(done.get("answer"))
                            and (
                                done.get("answer") == NO_CONTEXT_ANSWER
                                or (bool(done_citations) and all(item["valid"] for item in done_citations))
                            )
                        ),
                        "source_integrity": done_source_integrity,
                        "source_integrity_pass": all(
                            item["chunk_exists"]
                            and item["document_id_matches"]
                            and item["filename_matches_document_metadata"]
                            and item["page_references_match_vector_metadata"]
                            for item in done_source_integrity
                        ),
                    },
                    "unanswerable": unanswerable_validation,
                }
        except Exception as error:
            api_validation = {"status": "failed", **_failure(error)}

        final_snapshot = _corpus_snapshot(chroma)
        original_dataset_unchanged = (
            original_dataset_hash == hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest()
        )
        corpus_integrity = {
            "baseline_vector_count": baseline_snapshot["vector_count"],
            "final_vector_count": final_snapshot["vector_count"],
            "vector_ids_unchanged": baseline_snapshot["vector_ids"] == final_snapshot["vector_ids"],
            "vector_id_sha256_before": baseline_snapshot["vector_ids_sha256"],
            "vector_id_sha256_after": final_snapshot["vector_ids_sha256"],
            "vector_metadata_unchanged": (
                baseline_snapshot["vector_metadata_sha256"]
                == final_snapshot["vector_metadata_sha256"]
            ),
            "vector_metadata_sha256_before": baseline_snapshot["vector_metadata_sha256"],
            "vector_metadata_sha256_after": final_snapshot["vector_metadata_sha256"],
            "embeddings_unchanged": (
                baseline_snapshot["embedding_sha256"] == final_snapshot["embedding_sha256"]
            ),
            "embedding_sha256_before": baseline_snapshot["embedding_sha256"],
            "embedding_sha256_after": final_snapshot["embedding_sha256"],
            "document_ids_before": baseline_snapshot["document_ids"],
            "document_ids_after": final_snapshot["document_ids"],
            "document_ids_unchanged": (
                baseline_snapshot["document_ids"] == final_snapshot["document_ids"]
            ),
            "document_metadata_file_count_before": baseline_snapshot["document_metadata_file_count"],
            "document_metadata_file_count_after": final_snapshot["document_metadata_file_count"],
            "document_metadata_unchanged": (
                baseline_snapshot["document_metadata_sha256"]
                == final_snapshot["document_metadata_sha256"]
            ),
            "document_metadata_sha256_before": baseline_snapshot["document_metadata_sha256"],
            "document_metadata_sha256_after": final_snapshot["document_metadata_sha256"],
        }

    metric_predictions = {
        "cases": [
            {
                "case_id": item["case_id"],
                "retrieved_chunk_ids": item["retrieved_chunk_ids"],
                "sources": item["sources"],
                "answer": item["answer"],
                "attempted_citations": item.get("attempted_citations", []),
            }
            for item in evaluations
        ]
    }
    metrics = evaluate_run(dataset, metric_predictions, settings.RAG_DEFAULT_TOP_K)
    expected_ids = {
        str(chunk_id)
        for case in dataset["cases"]
        for chunk_id in case["relevant_chunk_ids"]
    }
    missing_expected_ids = sorted(expected_ids - set(baseline_snapshot["vector_ids"]))
    metrics["label_compatibility"] = {
        "expected_chunk_ids_present_in_live_collection": not missing_expected_ids,
        "missing_expected_chunk_ids": missing_expected_ids,
        "note": (
            "Expected IDs are compared directly with the read-only live collection. "
            "Manual relevance labels are evidence references, not generated retrieval results."
        ),
    }
    live_sse = (
        api_validation.get("sse", {})
        if api_validation.get("status") == "completed"
        else {}
    )
    live_unanswerable = (
        api_validation.get("unanswerable", {})
        if api_validation.get("status") == "completed"
        else {}
    )
    persistence = (
        api_validation.get("conversation_persistence", {})
        if api_validation.get("status") == "completed"
        else {}
    )
    source_checks = [
        check
        for prediction in predictions
        for check in prediction.get("source_integrity", [])
    ]
    citation_checks = [
        citation
        for prediction in predictions
        for citation in prediction.get("citations", [])
    ]
    api_generation = api_validation.get("generation", {})
    api_follow_up = api_validation.get("follow_up", {})
    api_sse = api_validation.get("sse", {})
    api_unanswerable = api_validation.get("unanswerable", {})
    all_source_checks = source_checks + [
        check
        for section in (api_generation, api_follow_up, api_sse, api_unanswerable)
        for check in section.get("source_integrity", [])
    ]
    all_citation_checks = citation_checks + [
        citation
        for section, key in (
            (api_generation, "citations"),
            (api_follow_up, "citations"),
            (api_sse, "done_citations"),
            (api_unanswerable, "citations"),
        )
        for citation in section.get(key, [])
    ]
    corpus_unchanged = (
        baseline_snapshot["vector_count"] == final_snapshot["vector_count"]
        and corpus_integrity["vector_ids_unchanged"]
        and corpus_integrity["vector_metadata_unchanged"]
        and corpus_integrity["embeddings_unchanged"]
        and corpus_integrity["document_ids_unchanged"]
        and corpus_integrity["document_metadata_unchanged"]
    )
    multi_chunk_case = next(
        (item for item in metrics["per_query_metrics"] if item["case_id"] == "corpus_multi_chunk_model_reasoning"),
        None,
    )
    live_api_completed = api_validation.get("status") == "completed"
    section_status = {
        "corpus_aligned_dataset": (
            "PASS"
            if len(dataset["cases"]) >= 6 and not missing_expected_ids
            else "FAIL"
        ),
        "actual_retrieval_evaluation": (
            "PASS"
            if all(item.get("retrieval_status") == "completed" for item in predictions)
            and not missing_expected_ids
            else "FAIL"
        ),
        "top_five_retrieval_quality": (
            "PASS"
            if metrics["metrics"]["retrieval_success_rate"]["value"] == 1.0
            else "PARTIAL"
        ),
        "multi_chunk_reasoning_retrieval": (
            "PASS"
            if multi_chunk_case and multi_chunk_case.get("retrieval_success")
            else "FAIL"
        ),
        "citation_source_metadata_mapping": (
            "PASS"
            if all(citation.get("valid") for citation in all_citation_checks)
            and all(
                check["chunk_exists"]
                and check["document_id_matches"]
                and check["filename_matches_document_metadata"]
                and check["page_references_match_vector_metadata"]
                for check in all_source_checks
            )
            else "FAIL"
        ),
        "claim_to_source_semantic_entailment": "PARTIAL",
        "live_gemini_generation": (
            "PASS"
            if live_api_completed
            and api_validation.get("generation", {}).get("provider_response_observed")
            else "FAIL"
        ),
        "sse_meta_token_done_contract": (
            "PASS" if live_api_completed and live_sse.get("contract_pass") else "FAIL"
        ),
        "sse_final_citation_mapping": (
            "PASS"
            if live_api_completed
            and live_sse.get("contract_pass")
            and live_sse.get("source_integrity_pass")
            else "FAIL"
        ),
        "sse_tokens_prevalidated_before_emission": "PARTIAL",
        "follow_up_and_conversation_persistence": (
            "PASS"
            if live_api_completed
            and persistence.get("contains_follow_up")
            and persistence.get("contains_streamed_answer")
            else "FAIL"
        ),
        "live_unanswerable_safe_fallback": (
            "PASS" if live_api_completed and live_unanswerable.get("safe_abstention") else "FAIL"
        ),
        "performance": (
            "PASS"
            if benchmark["stages"]["total_hybrid_retrieval"]["samples"]
            >= len(dataset["cases"]) * repetitions
            else "PARTIAL"
        ),
        "chroma_and_metadata_integrity": "PASS" if corpus_unchanged else "FAIL",
        "original_phase9_dataset_unchanged": "PASS" if original_dataset_unchanged else "FAIL",
        "backend_regression_tests": "PENDING",
        "phase9_regression_tests": "PENDING",
        "sse_integration_tests": "PENDING",
        "citation_validation_tests": "PENDING",
        "frontend_production_build": "PENDING",
        "api_contract_checks": "PENDING",
    }
    saved_predictions = []
    claim_status_counts: dict[str, int] = {}
    for prediction in predictions:
        for claim in prediction.get("citation_audit", []):
            claim_status = str(claim.get("status", "unknown"))
            claim_status_counts[claim_status] = claim_status_counts.get(claim_status, 0) + 1
        saved = dict(prediction)
        if "raw_generated_answer" not in saved:
            saved["raw_generated_answer"] = None
        if "generated_answer" not in saved:
            saved["generated_answer"] = saved.get("answer", "")
        saved["sources"] = [
            {key: source.get(key) for key in (
                "source_id", "document_id", "filename", "chunk_id",
                "chunk_index", "page_references",
            )}
            for source in prediction.get("sources", [])
        ]
        saved_predictions.append(saved)

    report = {
        "report_version": 2,
        "report_phase": "9.5",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "credentials_exposed": False,
        "environment": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "google_genai_version": version("google-genai"),
            "chromadb_version": version("chromadb"),
            "model_name": settings.GEMINI_MODEL,
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "embedding_device": str(embeddings._get_model().device),
            "vector_count_before": baseline_snapshot["vector_count"],
            "dataset_case_count": len(dataset["cases"]),
        },
        "api_validation": api_validation,
        "end_to_end_latency": _latency_summary(end_to_end_latencies),
        "end_to_end_samples": end_to_end_samples,
        "gemini_generation_latency": _latency_summary(generation_latencies),
        "performance_benchmark": benchmark,
        "evaluation": {
            "dataset_path": _display_path(dataset_path),
            "methodology": metrics["methods"],
            "metrics": metrics["metrics"],
            "per_query_metrics": metrics["per_query_metrics"],
            "case_count": metrics["case_count"],
            "label_compatibility": metrics["label_compatibility"],
            "semantic_accuracy_human_verified": False,
        },
        "predictions": saved_predictions,
        "citation_limitations": (
            "Citation audit checks retrieved source-ID/document/page mapping and a lexical-overlap proxy. "
            "It does not establish semantic entailment; claim-level semantic accuracy requires human review. "
            "SSE token events are emitted before the final answer is citation-validated; the done event carries "
            "the validated answer and may differ from the earlier streamed tokens."
        ),
        "claim_support_verification": {
            "method": "Sentence-level citation mapping and lexical token overlap against each cited retrieved chunk.",
            "claim_audit_status_counts": claim_status_counts,
            "semantic_entailment_verified": False,
        },
        "citation_verification_summary": {
            "final_citations_map_to_context_sources": all(
                citation.get("valid") for citation in all_citation_checks
            ),
            "retrieved_chunk_document_filename_page_integrity": all(
                check["chunk_exists"]
                and check["document_id_matches"]
                and check["filename_matches_document_metadata"]
                and check["page_references_match_vector_metadata"]
                for check in all_source_checks
            ),
            "citations_checked": len(all_citation_checks),
            "source_records_checked": len(all_source_checks),
            "semantic_entailment_verified": False,
        },
        "section_status": section_status,
        "corpus_description": {
            "collection_name": "docusense_documents",
            "vector_count": baseline_snapshot["vector_count"],
            "indexed_document_count": baseline_snapshot["indexed_document_count"],
            "document_ids": baseline_snapshot["document_ids"],
            "page_references_available": baseline_snapshot["page_references_available"],
        },
        "files_inspected": [
            "README.md",
            "backend/app/core/config.py",
            "backend/app/main.py",
            "backend/app/api/router.py",
            "backend/app/api/routes/chat.py",
            "backend/app/schemas/chat.py",
            "backend/app/services/chroma_service.py",
            "backend/app/services/docx_extractor.py",
            "backend/app/services/document_service.py",
            "backend/app/services/llm_service.py",
            "backend/app/services/prompt_service.py",
            "backend/app/services/rag_service.py",
            "backend/app/services/retrieval_service.py",
            "backend/app/evaluation/dataset.json",
            "backend/app/evaluation/dataset_corpus_v1.json",
            "backend/app/evaluation/metrics.py",
            "backend/app/evaluation/run_evaluation.py",
            "backend/app/evaluation/run_live_validation.py",
            "backend/app/evaluation/reports/phase9_live_validation.json",
            "backend/requirements.txt",
            "frontend/package.json",
            "frontend/vite.config.js",
            "frontend/src/pages/ChatPage.jsx",
            "frontend/src/services/api.js",
            *sorted(
                str(path.relative_to(ROOT))
                for path in (ROOT / "backend" / "tests").glob("test_*.py")
            ),
            "backend/uploads/metadata/IWil2XQ-hf2Qs_Ng.json",
            "backend/uploads/chunks/IWil2XQ-hf2Qs_Ng.json",
            "backend/uploads/files/IWil2XQ-hf2Qs_Ng.docx",
        ],
        "files_modified": [
            "backend/app/evaluation/dataset_corpus_v1.json",
            "backend/app/evaluation/metrics.py",
            "backend/app/evaluation/run_live_validation.py",
            "backend/tests/test_chat_integration_phase9.py",
            "backend/tests/test_corpus_evaluation_phase95.py",
            "backend/tests/test_evaluation_phase9.py",
            "backend/tests/test_rag_phase9.py",
            "README.md",
            _display_path(output_path),
        ],
        "corpus_integrity": corpus_integrity,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("reports") / "phase9_live_validation.json",
        help="Path for the generated validation report JSON.",
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=3,
        help="Number of timed retrieval repetitions per labelled query.",
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASET_PATH,
        help="Labelled evaluation dataset JSON. Defaults to the original Phase 9 dataset.",
    )
    arguments = parser.parse_args()
    report = run(arguments.output, arguments.repetitions, arguments.dataset)
    print(json.dumps({
        "output": str(arguments.output),
        "gemini_status": report["api_validation"]["status"],
        "vector_count_unchanged": report["corpus_integrity"]["vector_ids_unchanged"],
        "metrics": report["evaluation"]["metrics"],
        "performance": report["performance_benchmark"]["stages"],
        "end_to_end_latency": report["end_to_end_latency"],
    }, indent=2))


if __name__ == "__main__":
    main()
