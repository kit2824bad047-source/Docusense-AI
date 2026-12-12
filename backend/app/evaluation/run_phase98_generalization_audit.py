"""Read-only retrieval generalization audit for the persisted corpus."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.evaluation.run_live_validation import _corpus_snapshot
from app.services.chroma_service import ChromaService, STOP_WORDS, TOKEN_PATTERN
from app.services.embedding_service import EmbeddingService, MODEL_NAME, VECTOR_DIMENSIONS
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
EVALUATION_DIR = Path(__file__).parent
ORIGINAL_DATASET = EVALUATION_DIR / "dataset_corpus_v1.json"
PARAPHRASE_DATASET = EVALUATION_DIR / "dataset_corpus_v2_independent_paraphrases.json"
DEFAULT_OUTPUT = EVALUATION_DIR / "reports" / "phase9_8_generalization_audit.json"


def _query_vector(embedder: EmbeddingService, query: str, suffix: str) -> list[float]:
    return embedder.generate_individual(
        {"chunk_id": f"phase98-{suffix}", "chunk_index": 0, "text": query},
        "phase98-query",
    )["vector"]


def _ranked(matches: list[dict[str, Any]], expected: set[str]) -> list[dict[str, Any]]:
    return [
        {
            "rank": rank,
            "chunk_id": str(match["chunk_id"]),
            "chunk_index": match.get("chunk_index"),
            "relevant": str(match["chunk_id"]) in expected,
            "cosine_distance": match.get("cosine_distance"),
            "similarity": match.get("similarity"),
            "bm25_score": match.get("keyword_score"),
            "hybrid_score": match.get("hybrid_score"),
            "rerank_score": match.get("rerank_score"),
            "relevance_score": match.get("relevance_score"),
            "section_title": match.get("section_title") or "",
            "adjacent_to_chunk_id": match.get("adjacent_to_chunk_id"),
            "chunk_overlap_chars": match.get("chunk_overlap_chars"),
        }
        for rank, match in enumerate(matches, 1)
    ]


def _metric_for_case(case: dict[str, Any], matches: list[dict[str, Any]]) -> dict[str, Any]:
    expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
    ids = [str(match["chunk_id"]) for match in matches[:5]]
    unique_ids = set(ids)
    hits = len(expected & unique_ids)
    first_rank = next(
        (rank for rank, chunk_id in enumerate(ids, 1) if chunk_id in expected),
        None,
    )
    if not expected:
        return {
            "answerable": False,
            "precision_at_5": None,
            "recall_at_5": None,
            "mrr": None,
            "retrieval_success": None,
            "retrieved_chunk_ids": ids,
        }
    return {
        "answerable": True,
        "precision_at_5": hits / 5,
        "recall_at_5": hits / len(expected),
        "mrr": 1 / first_rank if first_rank else 0.0,
        "retrieval_success": bool(hits),
        "retrieved_chunk_ids": ids,
    }


def _aggregate_metrics(cases: list[dict[str, Any]], results: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    answerable = []
    duplicate_count = 0
    retrieved_count = 0
    unanswerable_with_results = 0
    for case in cases:
        matches = results[str(case["case_id"])]
        top = matches[:5]
        ids = [str(match["chunk_id"]) for match in top]
        duplicate_count += len(ids) - len(set(ids))
        retrieved_count += len(ids)
        if case.get("unanswerable") or not case.get("relevant_chunk_ids"):
            unanswerable_with_results += bool(ids)
            continue
        metric = _metric_for_case(case, top)
        answerable.append(metric)
    count = len(answerable)
    return {
        "answerable_cases": count,
        "precision_at_5": statistics.mean(item["precision_at_5"] for item in answerable) if count else None,
        "recall_at_5": statistics.mean(item["recall_at_5"] for item in answerable) if count else None,
        "mrr": statistics.mean(item["mrr"] for item in answerable) if count else None,
        "retrieval_success_count": sum(bool(item["retrieval_success"]) for item in answerable),
        "retrieval_success_rate": (
            sum(bool(item["retrieval_success"]) for item in answerable) / count if count else None
        ),
        "duplicate_retrieval_rate": duplicate_count / retrieved_count if retrieved_count else None,
        "duplicate_count": duplicate_count,
        "retrieved_count": retrieved_count,
        "unanswerable_queries_with_any_retrieval": int(unanswerable_with_results),
        "method": {
            "precision_at_5": "Unique labelled relevant chunks in top five divided by five, averaged over answerable queries.",
            "recall_at_5": "Unique labelled relevant chunks in top five divided by labelled relevant chunks, averaged over answerable queries.",
            "mrr": "Mean reciprocal rank of the first labelled relevant chunk in top five; misses contribute zero.",
            "retrieval_success_rate": "Answerable queries with at least one labelled relevant chunk in top five divided by answerable queries.",
            "duplicate_retrieval_rate": "Repeated IDs in top-five lists divided by all returned top-five IDs.",
        },
    }


def _expected_positions(matches: list[dict[str, Any]], expected: set[str]) -> dict[str, Any]:
    ranks = {
        str(match["chunk_id"]): rank
        for rank, match in enumerate(matches, 1)
    }
    return {
        chunk_id: {"rank": ranks.get(chunk_id), "present": chunk_id in ranks}
        for chunk_id in sorted(expected)
    }


def _stage_diagnostics(
    query: str,
    document_id: str | None,
    vector: list[float],
    expected: set[str],
    chroma: ChromaService,
    retrieval: RetrievalService,
    max_distance: float,
    candidate_limit: int,
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    semantic = chroma.search(vector, query, document_id, candidate_limit)["matches"]
    keyword = chroma.keyword_search(query, document_id, candidate_limit)["matches"]
    fused = retrieval.fuse_candidates(
        [dict(match) for match in semantic],
        [dict(match) for match in keyword],
        retrieval.semantic_weight,
        retrieval.keyword_weight,
        max_distance,
    )
    adjacent = chroma.adjacent_chunks(fused[:20])
    expanded = retrieval.add_adjacent_candidates(
        [dict(match) for match in fused],
        [dict(match) for match in adjacent],
    )
    reranked = retrieval._rerank(query, expanded)
    stage_results = {
        "semantic_top_20": semantic,
        "bm25_top_20": keyword,
        "hybrid_fusion": fused,
        "after_adjacent_expansion": expanded,
        "reranked": reranked,
    }
    stage_positions = {
        stage_name: {
            str(match["chunk_id"]): rank
            for rank, match in enumerate(matches, 1)
        }
        for stage_name, matches in stage_results.items()
    }
    exclusion_analysis = {}
    for chunk_id in sorted(expected):
        semantic_rank = stage_positions["semantic_top_20"].get(chunk_id)
        bm25_rank = stage_positions["bm25_top_20"].get(chunk_id)
        hybrid_rank = stage_positions["hybrid_fusion"].get(chunk_id)
        adjacent_rank = stage_positions["after_adjacent_expansion"].get(chunk_id)
        final_rank = stage_positions["reranked"].get(chunk_id)
        if semantic_rank is None and bm25_rank is None:
            reason = "Absent from both initial candidate lists; adjacent expansion requires another candidate in the same document to seed it."
        elif hybrid_rank is None:
            reason = "Generated initially but removed before fusion, typically by the configured semantic distance filter."
        elif hybrid_rank > 20 and adjacent_rank is not None:
            reason = "Present in hybrid candidates but below the top-20 adjacency seed cutoff; it cannot seed neighbor recovery."
        elif final_rank is not None and final_rank > 5:
            reason = "Survives candidate generation but is ranked below top five after fusion/reranking."
        else:
            reason = "Present in the final top five."
        exclusion_analysis[chunk_id] = {
            "semantic_rank": semantic_rank,
            "bm25_rank": bm25_rank,
            "hybrid_rank": hybrid_rank,
            "after_adjacency_rank": adjacent_rank,
            "reranked_rank": final_rank,
            "reason": reason,
        }
    report = {
        "candidate_limit": candidate_limit,
        "expected_positions": {
            name: _expected_positions(matches, expected)
            for name, matches in stage_results.items()
        },
        "candidate_exclusion_analysis": exclusion_analysis,
        "semantic_top_20": _ranked(semantic, expected),
        "bm25_top_20": _ranked(keyword, expected),
        "hybrid_ranking": _ranked(fused, expected),
        "after_adjacent_expansion": _ranked(expanded, expected),
        "reranked_candidates": _ranked(reranked, expected),
        "final_top_5": _ranked(reranked[:5], expected),
    }
    return report, stage_results


def _prf_terms(
    query: str,
    semantic_candidates: list[dict[str, Any]],
    corpus_texts: list[str],
    limit: int = 5,
) -> list[str]:
    query_tokens = {
        token.casefold()
        for token in TOKEN_PATTERN.findall(query)
    }
    document_frequency = Counter(
        token
        for text in corpus_texts
        for token in set(TOKEN_PATTERN.findall(text.casefold()))
    )
    candidate_frequency = Counter()
    for match in semantic_candidates[:3]:
        candidate_frequency.update(
            token.casefold()
            for token in TOKEN_PATTERN.findall(str(match.get("chunk_text", "")).casefold())
            if token.casefold() not in STOP_WORDS
            and len(token) >= 4
            and token.casefold() not in query_tokens
        )
    total_documents = max(1, len(corpus_texts))
    weighted_terms = []
    for token, frequency in candidate_frequency.items():
        inverse_document_frequency = math.log(
            (total_documents + 1) / (document_frequency[token] + 1)
        ) + 1
        weighted_terms.append((frequency * inverse_document_frequency, token))
    return [
        token
        for _, token in sorted(weighted_terms, key=lambda item: (-item[0], item[1]))[:limit]
    ]


def _metrics_for_variant(
    datasets: dict[str, dict[str, Any]],
    variant_results: dict[str, dict[str, list[dict[str, Any]]]],
) -> dict[str, Any]:
    return {
        dataset_name: _aggregate_metrics(dataset["cases"], variant_results[dataset_name])
        for dataset_name, dataset in datasets.items()
    }


def _summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"samples": 0, "mean_ms": None, "p95_ms": None}
    ordered = sorted(values)
    return {
        "samples": len(values),
        "mean_ms": statistics.mean(values),
        "p95_ms": ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)],
    }


def _rank_case_results(
    cases: list[dict[str, Any]],
    variant_results: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    output = []
    for case in cases:
        matches = variant_results[str(case["case_id"])]
        output.append({
            "case_id": str(case["case_id"]),
            "question": str(case["question"]),
            "unanswerable": bool(case.get("unanswerable")),
            "expected_relevant_chunk_ids": [
                str(item) for item in case.get("relevant_chunk_ids", [])
            ],
            **_metric_for_case(case, matches),
        })
    return output


def run(
    output_path: Path,
    repetitions: int = 20,
    backend_test_status: str = "PARTIAL",
    backend_test_count: int | None = None,
    frontend_build_status: str = "PARTIAL",
) -> dict[str, Any]:
    if repetitions < 1:
        raise ValueError("Repetitions must be at least one.")
    for name, value in (
        ("backend test", backend_test_status),
        ("frontend build", frontend_build_status),
    ):
        if value not in {"PASS", "FAIL", "PARTIAL"}:
            raise ValueError(f"{name.title()} status must be PASS, FAIL, or PARTIAL.")

    settings = get_settings()
    datasets = {
        "original_corpus_v1": json.loads(ORIGINAL_DATASET.read_text(encoding="utf-8")),
        "independent_paraphrases_v2": json.loads(PARAPHRASE_DATASET.read_text(encoding="utf-8")),
    }
    original_bytes = ORIGINAL_DATASET.read_bytes()
    paraphrase_bytes = PARAPHRASE_DATASET.read_bytes()
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    embedder = EmbeddingService(settings.UPLOAD_DIR)
    base_retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        settings.RAG_RERANK_ENABLED,
    )
    snapshot_before = _corpus_snapshot(chroma)
    max_distance = settings.RAG_MAX_COSINE_DISTANCE
    candidate_k = min(
        max(settings.RAG_DEFAULT_TOP_K * base_retrieval.candidate_multiplier, settings.RAG_DEFAULT_TOP_K),
        100,
    )
    collection = chroma.get_client_and_collection(str(chroma.chroma_dir))[1]
    stored = collection.get(include=["documents", "metadatas"])
    corpus_texts = [str(text or "") for text in (stored.get("documents") or [])]
    corpus_text_by_id = {
        str(chunk_id): str(text or "")
        for chunk_id, text in zip(stored.get("ids") or [], stored.get("documents") or [])
    }
    metadata_rows = stored.get("metadatas") or []
    nonempty_titles = sum(
        bool(str(metadata.get("section_title", "")).strip())
        for metadata in metadata_rows if metadata
    )
    persisted_embeddings = chroma.get_embeddings(snapshot_before["document_ids"][0])
    chunk_vectors = {
        str(item["chunk_id"]): np.asarray(item["vector"], dtype=np.float32)
        for item in persisted_embeddings["embeddings"]
        if item.get("vector") is not None
    }
    vector_checks = []
    for item in persisted_embeddings["embeddings"]:
        vector = np.asarray(item.get("vector", []), dtype=np.float32)
        vector_checks.append({
            "chunk_id": str(item.get("chunk_id", "")),
            "model_name": item.get("model_name"),
            "model_revision": item.get("model_revision"),
            "vector_dimensions": int(vector.size),
            "norm": float(np.linalg.norm(vector)) if vector.size else None,
            "valid": (
                item.get("model_name") == MODEL_NAME
                and item.get("model_revision") == MODEL_NAME
                and vector.shape == (VECTOR_DIMENSIONS,)
                and np.isfinite(vector).all()
                and np.isclose(float(np.linalg.norm(vector)), 1.0, rtol=1e-3, atol=1e-3)
            ),
        })
    vector_consistency = {
        "stored_embedding_count": len(vector_checks),
        "valid_count": sum(bool(item["valid"]) for item in vector_checks),
        "invalid_count": sum(not bool(item["valid"]) for item in vector_checks),
        "models": sorted({str(item["model_name"]) for item in vector_checks}),
        "model_revisions": sorted({str(item["model_revision"]) for item in vector_checks}),
        "dimensions": sorted({int(item["vector_dimensions"]) for item in vector_checks}),
        "normalization": "All stored vectors checked for finite values and L2 norm approximately 1.",
    }

    # Dataset order is intentionally used only for a paired wording comparison;
    # the relevant chunk labels must agree before the comparison is reported.
    original_cases = datasets["original_corpus_v1"]["cases"]
    paraphrase_cases = datasets["independent_paraphrases_v2"]["cases"]
    paired_indices = {
        str(case["case_id"]): index
        for index, case in enumerate(original_cases)
    }
    diagnostics: dict[str, dict[str, Any]] = {}
    query_state: dict[str, dict[str, Any]] = {}
    expansion_terms: dict[str, list[str]] = {}
    expansion_embedding_ms: dict[str, float] = {}
    for dataset_name, dataset in datasets.items():
        diagnostics[dataset_name] = {}
        query_state[dataset_name] = {}
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            question = str(case["question"])
            started = time.perf_counter()
            vector = _query_vector(embedder, question, case_id)
            embedding_ms = (time.perf_counter() - started) * 1000
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            diag, stages = _stage_diagnostics(
                question,
                case.get("document_id"),
                vector,
                expected,
                chroma,
                base_retrieval,
                max_distance,
                candidate_k,
            )
            expected_similarities = {}
            query_content_tokens = {
                token.casefold()
                for token in TOKEN_PATTERN.findall(question)
                if token.casefold() not in STOP_WORDS
            }
            lexical_comparison = {}
            for chunk_id in sorted(expected):
                stored_vector = chunk_vectors.get(chunk_id)
                expected_similarities[chunk_id] = (
                    float(np.dot(np.asarray(vector, dtype=np.float32), stored_vector))
                    if stored_vector is not None else None
                )
                target_tokens = {
                    token.casefold()
                    for token in TOKEN_PATTERN.findall(corpus_text_by_id.get(chunk_id, "").casefold())
                    if token.casefold() not in STOP_WORDS
                }
                lexical_comparison[chunk_id] = {
                    "query_content_terms": sorted(query_content_tokens),
                    "matched_terms": sorted(query_content_tokens & target_tokens),
                    "unmatched_terms": sorted(query_content_tokens - target_tokens),
                    "query_term_coverage": (
                        len(query_content_tokens & target_tokens) / len(query_content_tokens)
                        if query_content_tokens else None
                    ),
                    "section_title": next(
                        (
                            str(metadata.get("section_title", ""))
                            for stored_id, metadata in zip(
                                stored.get("ids") or [],
                                metadata_rows,
                            )
                            if str(stored_id) == chunk_id and metadata
                        ),
                        "",
                    ),
                }
            semantic_top = stages["semantic_top_20"]
            terms = _prf_terms(question, semantic_top, corpus_texts)
            expanded_query = " ".join([question] + terms) if terms else question
            expansion_start = time.perf_counter()
            expanded_vector = _query_vector(embedder, expanded_query, f"{case_id}-prf")
            expansion_embedding_ms[case_id] = (time.perf_counter() - expansion_start) * 1000
            expanded_result = base_retrieval.search(
                expanded_vector,
                expanded_query,
                case.get("document_id"),
                5,
                max_cosine_distance=max_distance,
            )["matches"]
            diagnostics[dataset_name][case_id] = {
                "question": question,
                "question_type": case.get("question_type"),
                "document_filter": case.get("document_id"),
                "expected_relevant_chunk_ids": sorted(expected),
                "embedding": {
                    "model_name": MODEL_NAME,
                    "dimensions": len(vector),
                    "norm": float(np.linalg.norm(np.asarray(vector, dtype=np.float32))),
                    "expected_chunk_cosine_similarities": expected_similarities,
                    "query_term_overlap_with_expected_chunks": lexical_comparison,
                    "query_embedding_ms": embedding_ms,
                },
                "stages": diag,
                "pseudo_relevance_expansion": {
                    "method": "Top-three semantic candidates; select up to five non-query content terms by term frequency times corpus IDF. No labels or expected IDs are used.",
                    "added_terms": terms,
                    "expanded_query": expanded_query,
                    "embedding_ms": expansion_embedding_ms[case_id],
                    "top_5": _ranked(expanded_result, expected),
                },
            }
            query_state[dataset_name][case_id] = {
                "case": case,
                "query": question,
                "vector": vector,
                "embedding_ms": embedding_ms,
                "diagnostic": diag,
                "stages": stages,
                "expanded_query": expanded_query,
                "expanded_vector": expanded_vector,
                "expanded_result": expanded_result,
            }
            expansion_terms[f"{dataset_name}:{case_id}"] = terms

    embedding_comparisons = []
    for index, paraphrase_case in enumerate(paraphrase_cases):
        original_case = original_cases[index] if index < len(original_cases) else None
        expected = {
            str(value) for value in paraphrase_case.get("relevant_chunk_ids", [])
        }
        original_expected = (
            {str(value) for value in original_case.get("relevant_chunk_ids", [])}
            if original_case else set()
        )
        para_state = query_state["independent_paraphrases_v2"][str(paraphrase_case["case_id"])]
        original_state = (
            query_state["original_corpus_v1"][str(original_case["case_id"])]
            if original_case else None
        )
        similarities = {}
        for chunk_id in sorted(expected | original_expected):
            stored_vector = chunk_vectors.get(chunk_id)
            similarities[chunk_id] = {
                "original_query_cosine": (
                    float(np.dot(np.asarray(original_state["vector"], dtype=np.float32), stored_vector))
                    if original_state and stored_vector is not None else None
                ),
                "paraphrase_query_cosine": (
                    float(np.dot(np.asarray(para_state["vector"], dtype=np.float32), stored_vector))
                    if stored_vector is not None else None
                ),
                "label_sets_match": expected == original_expected,
            }
        embedding_comparisons.append({
            "original_case_id": str(original_case["case_id"]) if original_case else None,
            "paraphrase_case_id": str(paraphrase_case["case_id"]),
            "original_query": str(original_case["question"]) if original_case else None,
            "paraphrase_query": str(paraphrase_case["question"]),
            "label_sets_match": expected == original_expected,
            "expected_chunk_cosine_comparison": similarities,
        })

    experiment_specs: dict[str, dict[str, Any]] = {
        "semantic_only_top_5": {"description": "Raw semantic top-five, after the production distance limit."},
        "bm25_only_top_5": {"description": "Raw BM25 top-five."},
        "hybrid_current_top_5": {"description": "Current production retrieval service, including fusion, bounded adjacency, and configured reranking."},
        "hybrid_candidate_40": {"description": "Production retrieval with candidate multiplier 8, giving up to 40 initial candidates."},
        "hybrid_candidate_80": {"description": "Production retrieval with candidate multiplier 16, giving up to 80 initial candidates."},
        "pseudo_relevance_expansion": {"description": "Current production retrieval over a query expanded from its own top-three semantic results; no expected labels or IDs used."},
        "section_title_metadata_assisted": {"description": "Add section-title-only lexical candidates to the baseline. This tests stored heading metadata without changing the production service."},
    }
    variant_results: dict[str, dict[str, list[dict[str, Any]]]] = {
        variant: {dataset_name: {} for dataset_name in datasets}
        for variant in experiment_specs
    }
    case_experiments: dict[str, dict[str, list[dict[str, Any]]]] = {
        dataset_name: {} for dataset_name in datasets
    }
    candidate_services = {
        40: RetrievalService(
            chroma,
            settings.RAG_SEMANTIC_WEIGHT,
            settings.RAG_KEYWORD_WEIGHT,
            8,
            settings.RAG_RERANK_ENABLED,
        ),
        80: RetrievalService(
            chroma,
            settings.RAG_SEMANTIC_WEIGHT,
            settings.RAG_KEYWORD_WEIGHT,
            16,
            settings.RAG_RERANK_ENABLED,
        ),
    }

    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            state = query_state[dataset_name][case_id]
            vector = state["vector"]
            query = state["query"]
            document_id = case.get("document_id")
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            semantic = chroma.search(vector, query, document_id, 20)["matches"]
            keyword = chroma.keyword_search(query, document_id, 20)["matches"]
            semantic_top = [
                match for match in semantic
                if match.get("cosine_distance") is None
                or float(match["cosine_distance"]) <= max_distance
            ][:5]
            current = base_retrieval.search(
                vector, query, document_id, 5, max_cosine_distance=max_distance
            )["matches"]
            candidate_results = {
                "semantic_only_top_5": semantic_top,
                "bm25_only_top_5": keyword[:5],
                "hybrid_current_top_5": current,
                "hybrid_candidate_40": candidate_services[40].search(
                    vector, query, document_id, 5, max_cosine_distance=max_distance
                )["matches"],
                "hybrid_candidate_80": candidate_services[80].search(
                    vector, query, document_id, 5, max_cosine_distance=max_distance
                )["matches"],
                "pseudo_relevance_expansion": state["expanded_result"],
            }

            lexical_by_id = {
                str(match["chunk_id"]): dict(match)
                for match in keyword
            }
            query_terms = {
                token.casefold()
                for token in TOKEN_PATTERN.findall(query)
                if token.casefold() not in STOP_WORDS
            }
            if query_terms and nonempty_titles:
                # The candidate pool is read from existing Chroma metadata only.
                for match in semantic + keyword:
                    title_terms = {
                        token.casefold()
                        for token in TOKEN_PATTERN.findall(str(match.get("section_title", "")).casefold())
                        if token.casefold() not in STOP_WORDS
                    }
                    overlap = len(query_terms & title_terms)
                    if overlap:
                        chunk_id = str(match["chunk_id"])
                        lexical = lexical_by_id.get(chunk_id)
                        if lexical is None:
                            lexical = {**dict(match), "keyword_score": 0.0}
                            lexical_by_id[chunk_id] = lexical
                        lexical["keyword_score"] = float(
                            lexical.get("keyword_score") or 0.0
                        ) + float(overlap)
            metadata_fused = base_retrieval.fuse_candidates(
                [dict(match) for match in semantic],
                list(lexical_by_id.values()),
                base_retrieval.semantic_weight,
                base_retrieval.keyword_weight,
                max_distance,
            )
            metadata_expanded = chroma.adjacent_chunks(metadata_fused[:20])
            metadata_expanded = base_retrieval.add_adjacent_candidates(
                [dict(match) for match in metadata_fused],
                [dict(match) for match in metadata_expanded],
            )
            candidate_results["section_title_metadata_assisted"] = (
                base_retrieval._rerank(query, metadata_expanded)[:5]
                if metadata_expanded else []
            )
            case_experiments[dataset_name][case_id] = []
            for variant_name, matches in candidate_results.items():
                variant_results[variant_name][dataset_name][case_id] = matches
                case_experiments[dataset_name][case_id].append({
                    "variant": variant_name,
                    **_metric_for_case(case, matches),
                })

    experiment_results = {}
    for variant_name, spec in experiment_specs.items():
        by_dataset = {}
        for dataset_name, dataset in datasets.items():
            by_dataset[dataset_name] = {
                "metrics": _aggregate_metrics(
                    dataset["cases"],
                    variant_results[variant_name][dataset_name],
                ),
                "per_query": _rank_case_results(
                    dataset["cases"],
                    variant_results[variant_name][dataset_name],
                ),
            }
        experiment_results[variant_name] = {
            **spec,
            "by_dataset": by_dataset,
        }

    failed_queries = {}
    per_query_results = {}
    for dataset_name, dataset in datasets.items():
        failed_queries[dataset_name] = []
        per_query_results[dataset_name] = []
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            state = query_state[dataset_name][case_id]
            final_top = state["stages"]["reranked"][:5]
            final_ids = {str(match["chunk_id"]) for match in final_top}
            missing = sorted(expected - final_ids)
            summary = {
                "case_id": case_id,
                "query": str(case["question"]),
                "expected_relevant_chunk_ids": sorted(expected),
                "final_top_5_chunk_ids": [
                    str(match["chunk_id"]) for match in final_top
                ],
                "expected_positions_by_stage": state["diagnostic"]["expected_positions"],
                "missing_expected_chunk_ids": missing,
                "complete_retrieval": not missing if expected else None,
                "experiments": case_experiments[dataset_name][case_id],
            }
            per_query_results[dataset_name].append(summary)
            if expected and missing:
                failed_queries[dataset_name].append({
                    **summary,
                    "stage_rankings": state["diagnostic"],
                })

    pair_map = []
    for index, paraphrase_case in enumerate(paraphrase_cases):
        original_case = original_cases[index] if index < len(original_cases) else None
        pair_map.append({
            "original_case_id": str(original_case["case_id"]) if original_case else None,
            "paraphrase_case_id": str(paraphrase_case["case_id"]),
            "paired_by": "dataset order and same source-label set; label set equality is explicitly recorded in embedding comparison.",
            "label_sets_match": bool(
                original_case
                and {str(value) for value in original_case.get("relevant_chunk_ids", [])}
                == {str(value) for value in paraphrase_case.get("relevant_chunk_ids", [])}
            ),
        })

    timings: dict[str, list[float]] = {
        name: []
        for name in (
            "semantic_retrieval",
            "bm25_retrieval",
            "hybrid_candidate_20",
            "hybrid_candidate_40",
            "hybrid_candidate_80",
            "pseudo_relevance_expanded_retrieval",
        )
    }
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            state = query_state[dataset_name][str(case["case_id"])]
            query = state["query"]
            document_id = case.get("document_id")
            vector = state["vector"]
            expanded_query = state["expanded_query"]
            expanded_vector = state["expanded_vector"]
            for _ in range(repetitions):
                started = time.perf_counter()
                chroma.search(vector, query, document_id, candidate_k)
                timings["semantic_retrieval"].append((time.perf_counter() - started) * 1000)
                started = time.perf_counter()
                chroma.keyword_search(query, document_id, candidate_k)
                timings["bm25_retrieval"].append((time.perf_counter() - started) * 1000)
                started = time.perf_counter()
                base_retrieval.search(
                    vector, query, document_id, 5, max_cosine_distance=max_distance
                )
                timings["hybrid_candidate_20"].append((time.perf_counter() - started) * 1000)
                for candidate_limit, service in candidate_services.items():
                    started = time.perf_counter()
                    service.search(
                        vector, query, document_id, 5, max_cosine_distance=max_distance
                    )
                    timings[f"hybrid_candidate_{candidate_limit}"].append(
                        (time.perf_counter() - started) * 1000
                    )
                started = time.perf_counter()
                base_retrieval.search(
                    expanded_vector,
                    expanded_query,
                    document_id,
                    5,
                    max_cosine_distance=max_distance,
                )
                timings["pseudo_relevance_expanded_retrieval"].append(
                    (time.perf_counter() - started) * 1000
                )

    snapshot_after = _corpus_snapshot(chroma)
    integrity_keys = (
        "vector_count",
        "document_ids",
        "vector_ids_sha256",
        "vector_metadata_sha256",
        "embedding_sha256",
        "document_metadata_sha256",
    )
    unchanged = all(snapshot_before.get(key) == snapshot_after.get(key) for key in integrity_keys)
    all_pairs_match = all(item["label_sets_match"] for item in embedding_comparisons)
    clustering_failures = [
        item for dataset_failures in failed_queries.values()
        for item in dataset_failures
        if "clustering" in item["case_id"]
    ]
    report = {
        "report_version": 1,
        "phase": "9.8",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PARTIAL",
        "section_status": {
            "root_cause_analysis": "PARTIAL",
            "embedding_similarity_diagnostics": (
                "PASS" if vector_consistency["invalid_count"] == 0 else "FAIL"
            ),
            "semantic_bm25_candidate_rankings": "PASS",
            "query_representation_findings": "PARTIAL",
            "controlled_experiments": "PARTIAL",
            "original_vs_paraphrase_metrics": "PARTIAL",
            "latency_comparisons": "PASS",
            "recommendations": "PARTIAL",
            "backend_regression": backend_test_status,
            "frontend_build": frontend_build_status,
            "chroma_integrity": "PASS" if unchanged else "FAIL",
        },
        "credentials_exposed": False,
        "files_created": [
            "backend/app/evaluation/run_phase98_generalization_audit.py",
            output_path.relative_to(ROOT).as_posix(),
        ],
        "files_modified": ["README.md"],
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": __import__("os").cpu_count(),
            "embedding_model": MODEL_NAME,
            "embedding_device": str(embedder._get_model().device),
            "collection": "docusense_documents",
            "top_k": 5,
            "candidate_limit": candidate_k,
            "semantic_weight": base_retrieval.semantic_weight,
            "keyword_weight": base_retrieval.keyword_weight,
        },
        "corpus_and_metadata": {
            "vector_count_before": snapshot_before["vector_count"],
            "vector_count_after": snapshot_after["vector_count"],
            "document_ids_before": snapshot_before["document_ids"],
            "document_ids_after": snapshot_after["document_ids"],
            "section_title_metadata_nonempty_count": nonempty_titles,
            "section_title_metadata_total": len(metadata_rows),
            "page_references_available": snapshot_before["page_references_available"],
            "embedding_consistency": vector_consistency,
            "read_only": True,
        },
        "dataset_integrity": {
            "original_dataset_sha256": hashlib.sha256(original_bytes).hexdigest(),
            "paraphrase_dataset_sha256": hashlib.sha256(paraphrase_bytes).hexdigest(),
            "datasets_modified": False,
            "cases_per_dataset": {
                key: len(value["cases"]) for key, value in datasets.items()
            },
            "paired_case_mapping": pair_map,
            "all_pair_relevance_labels_match": all_pairs_match,
            "independent_label_review": (
                datasets["independent_paraphrases_v2"].get("label_review")
            ),
        },
        "embedding_diagnostics": {
            "method": "Generate each query with the configured local SentenceTransformer, L2-normalize it, and dot-product against the existing normalized stored chunk vectors. No corpus vectors are rewritten.",
            "model_revision": MODEL_NAME,
            "dimensions": VECTOR_DIMENSIONS,
            "normalization": "Query and stored vectors are checked to be approximately unit-normalized.",
            "paraphrase_vs_original": embedding_comparisons,
            "all_query_diagnostics": {
                dataset_name: {
                    case_id: {
                        "question": data["question"],
                        **data["embedding"],
                    }
                    for case_id, data in values.items()
                }
                for dataset_name, values in diagnostics.items()
            },
        },
        "candidate_generation": {
            "failure_definition": "An answerable case is included if any manually labelled relevant chunk is absent from the production final top five.",
            "failed_queries": failed_queries,
            "all_query_stage_summaries": per_query_results,
            "clustering_case_counted_as_failure": bool(clustering_failures),
            "notes": [
                "A reranker only sees the union of the semantic and BM25 candidate lists plus bounded exact-overlap adjacent chunks.",
                "The production max cosine distance is applied during hybrid fusion to candidates with a semantic distance; BM25-only candidates remain eligible.",
                "Semantic top-20 and BM25 top-20 rankings are recorded independently; hybrid rankings show where fusion moves or excludes labelled evidence.",
            ],
        },
        "controlled_experiments": {
            "baseline_configuration": {
                "semantic_weight": base_retrieval.semantic_weight,
                "keyword_weight": base_retrieval.keyword_weight,
                "candidate_multiplier": base_retrieval.candidate_multiplier,
                "candidate_limit": candidate_k,
                "reranking_enabled": base_retrieval.rerank_enabled,
            },
            "experiments": experiment_results,
            "pseudo_relevance_terms": expansion_terms,
            "interpretation": {
                "query_expansion": "Pseudo-relevance expansion is exploratory and may amplify an incorrect initial semantic result; this is an isolated experiment, not a production change.",
                "candidate_limits": "Candidate-limit experiments increase the initial candidate count while retaining fusion weights, distance limit, adjacency policy, and reranker.",
                "metadata_assisted": (
                    "Only persisted section-title metadata is tested as an additional metadata signal. "
                    "A single-document corpus cannot test cross-document metadata discrimination."
                ),
            },
        },
        "latency": {
            "repetitions_per_query": repetitions,
            "queries_per_dataset": {
                key: len(value["cases"]) for key, value in datasets.items()
            },
            "method": "Warm local ChromaDB read-only retrieval; query vectors and pseudo-expanded vectors are precomputed outside timed retrieval calls. p95 uses nearest-rank.",
            "measurements": {
                name: _summary(values) for name, values in timings.items()
            },
            "pseudo_relevance_query_embedding_ms": _summary(
                list(expansion_embedding_ms.values())
            ),
            "phase9_7_reference": {
                "hybrid_mean_ms": 46.84269041620913,
                "hybrid_p95_ms": 63.207300001522526,
                "samples": 240,
                "comparability": "Same implementation and persisted corpus are intended, but local load and cache state can vary; use the fresh Phase 9.8 baseline as the primary measurement.",
            },
            "gemini_latency_measured": False,
        },
        "root_cause_analysis": {
            "clustering_failures": [
                {
                    "dataset": dataset_name,
                    "case_id": item["case_id"],
                    "query": item["query"],
                    "missing_chunk_ids": item["missing_expected_chunk_ids"],
                    "expected_positions_by_stage": item["expected_positions_by_stage"],
                    "evidence": "Detailed semantic, BM25, hybrid, adjacency, and reranked rankings with similarity and scores are recorded in candidate_generation.failed_queries.",
                }
                for dataset_name, items in failed_queries.items()
                for item in items
                if "clustering" in item["case_id"]
            ],
            "lexical_analysis": {
                    "tokenizer": "Unicode alphanumeric tokenization; punctuation and hyphens split terms; stop words are removed for BM25.",
                "stemming_or_synonyms": False,
                "normalization": "Case-folding only; no stemming, acronym expansion, or synonym expansion.",
                "fusion": "Per-query min-max normalization is applied independently to candidate scores, then configured weighted fusion; normalized scales depend on the retrieved candidate pool.",
                "headings": f"{nonempty_titles} of {len(metadata_rows)} indexed Chroma rows have non-empty section_title metadata.",
            },
            "scope_limit": "The indexed corpus contains one document and each evaluation dataset has only five answerable cases; observations diagnose this corpus but do not establish broad-domain generalization.",
        },
        "recommendations": [
            {
                "recommendation": "Do not change the embedding model based on these results.",
                "evidence": "Existing vectors and query vectors use the same configured model, dimension, and normalization; candidate-level score evidence should be considered before any model migration.",
                "status": "No model change made.",
            },
            {
                "recommendation": "Evaluate candidate-pool and fusion normalization changes on a larger independently labelled corpus before production tuning.",
                "evidence": "Both datasets contain only five answerable questions and share the same underlying corpus and labels.",
                "status": "Recommended; not implemented.",
            },
            {
                "recommendation": "Persist reliable heading metadata during future approved ingestion and evaluate title-aware retrieval separately.",
                "evidence": f"Current section-title metadata has {nonempty_titles} non-empty values among {len(metadata_rows)} indexed chunks.",
                "status": "Recommended; no re-indexing performed.",
            },
        ],
        "regression_validation": {
            "backend_tests": {
                "status": backend_test_status,
                "test_count": backend_test_count,
            },
            "frontend_build": {"status": frontend_build_status},
            "production_retrieval_modified": False,
            "datasets_modified": False,
            "chroma_integrity": {
                "status": "PASS" if unchanged else "FAIL",
                "unchanged": unchanged,
                "read_only": True,
                "before": {
                    key: snapshot_before.get(key)
                    for key in integrity_keys
                },
                "after": {
                    key: snapshot_after.get(key)
                    for key in integrity_keys
                },
            },
            "no_api_credentials_read_or_reported": True,
        },
        "limitations": [
            "One agricultural-subsidy-fraud document and five answerable labels per dataset are insufficient to establish broad retrieval generalization.",
            "Both evaluation datasets use the same relevant chunk labels and source corpus; wording is varied, but the corpus and information needs are not independent.",
            "Unanswerable retrieval results are reported as counts, not a calibrated no-context generation accuracy measurement.",
            "No Gemini generation calls or semantic answer-entailment judgments were performed.",
            "No production retrieval settings, model, embeddings, collection, or stored metadata were changed.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument(
        "--backend-tests",
        choices=("PASS", "FAIL", "PARTIAL"),
        default="PARTIAL",
    )
    parser.add_argument("--backend-test-count", type=int, default=None)
    parser.add_argument(
        "--frontend-build",
        choices=("PASS", "FAIL", "PARTIAL"),
        default="PARTIAL",
    )
    args = parser.parse_args()
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    report = run(
        output_path,
        args.repetitions,
        args.backend_tests,
        args.backend_test_count,
        args.frontend_build,
    )
    print(json.dumps({
        "report": output_path.resolve().as_posix(),
        "overall_status": report["overall_status"],
        "section_status": report["section_status"],
        "experiments": {
            name: {
                dataset: result["metrics"]
                for dataset, result in item["by_dataset"].items()
            }
            for name, item in report["controlled_experiments"]["experiments"].items()
        },
        "latency": report["latency"]["measurements"],
        "corpus_integrity": report["regression_validation"]["chroma_integrity"]["status"],
    }, indent=2))


if __name__ == "__main__":
    main()
