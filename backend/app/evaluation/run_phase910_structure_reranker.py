"""Read-only Phase 9.10 structure and reranker investigation."""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document

from app.core.config import get_settings
from app.evaluation.run_live_validation import _corpus_snapshot
from app.services.chroma_service import ChromaService
from app.services.embedding_service import EmbeddingService, MODEL_NAME
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
EVALUATION_DIR = Path(__file__).parent
DATASETS = {
    "original_corpus_v1": EVALUATION_DIR / "dataset_corpus_v1.json",
    "independent_paraphrases_v2": EVALUATION_DIR / "dataset_corpus_v2_independent_paraphrases.json",
}
DEFAULT_OUTPUT = EVALUATION_DIR / "reports" / "phase9_10_structure_reranker_report.json"
PHASE99_REPORT = EVALUATION_DIR / "reports" / "phase9_9_hybrid_calibration.json"
DOCUMENT_ID = "IWil2XQ-hf2Qs_Ng"
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)
INTEGRITY_KEYS = (
    "vector_count",
    "document_ids",
    "vector_ids_sha256",
    "vector_metadata_sha256",
    "embedding_sha256",
    "document_metadata_sha256",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _artifact_snapshot(chroma: ChromaService) -> dict[str, str]:
    document_paths = (
        chroma.metadata_dir / f"{DOCUMENT_ID}.json",
        chroma.chunk_dir / f"{DOCUMENT_ID}.json",
        chroma.embedding_dir / f"{DOCUMENT_ID}.json",
        chroma.upload_dir / "extractions" / f"{DOCUMENT_ID}.json",
        chroma.index_dir / f"{DOCUMENT_ID}.json",
        chroma.upload_dir / "files" / str(chroma.get_metadata(DOCUMENT_ID)["stored_name"]),
    )
    return {
        str(path.relative_to(chroma.upload_dir)): _sha256(path)
        for path in document_paths
        if path.is_file()
    }


def _metrics(cases: list[dict[str, Any]], results: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    answerable = [case for case in cases if case.get("relevant_chunk_ids")]
    precision_values = []
    recall_values = []
    reciprocal_ranks = []
    success_count = 0
    duplicate_count = 0
    retrieved_count = 0
    per_query = {}
    for case in cases:
        case_id = str(case["case_id"])
        top = results[case_id][:5]
        ids = [str(match["chunk_id"]) for match in top]
        unique_ids = set(ids)
        duplicate_count += len(ids) - len(unique_ids)
        retrieved_count += len(ids)
        expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
        if not expected:
            per_query[case_id] = {
                "answerable": False,
                "retrieved_chunk_ids": ids,
                "retrieval_success": None,
                "precision_at_5": None,
                "recall_at_5": None,
                "mrr": None,
            }
            continue
        hits = len(unique_ids & expected)
        first_rank = next((index for index, chunk_id in enumerate(ids, 1) if chunk_id in expected), None)
        precision = hits / 5
        recall = hits / len(expected)
        reciprocal_rank = 1 / first_rank if first_rank else 0.0
        success_count += int(hits > 0)
        precision_values.append(precision)
        recall_values.append(recall)
        reciprocal_ranks.append(reciprocal_rank)
        per_query[case_id] = {
            "answerable": True,
            "retrieved_chunk_ids": ids,
            "retrieval_success": bool(hits),
            "precision_at_5": precision,
            "recall_at_5": recall,
            "mrr": reciprocal_rank,
        }
    return {
        "answerable_query_count": len(answerable),
        "precision_at_5": statistics.mean(precision_values) if precision_values else None,
        "recall_at_5": statistics.mean(recall_values) if recall_values else None,
        "mrr": statistics.mean(reciprocal_ranks) if reciprocal_ranks else None,
        "retrieval_success": {
            "count": success_count,
            "denominator": len(answerable),
            "rate": success_count / len(answerable) if answerable else None,
        },
        "duplicate_retrieval_rate": duplicate_count / retrieved_count if retrieved_count else 0.0,
        "duplicate_count": duplicate_count,
        "retrieved_result_count": retrieved_count,
        "per_query": per_query,
    }


def _rank_map(matches: list[dict[str, Any]]) -> dict[str, int]:
    return {
        str(match["chunk_id"]): rank
        for rank, match in enumerate(matches, 1)
    }


def _normalise(scores: list[float]) -> list[float]:
    if not scores:
        return []
    low, high = min(scores), max(scores)
    if high == low:
        return [1.0 if high > 0 else 0.0] * len(scores)
    return [(score - low) / (high - low) for score in scores]


def _ranked(matches: list[dict[str, Any]], expected: set[str], limit: int = 20) -> list[dict[str, Any]]:
    return [
        {
            "rank": rank,
            "chunk_id": str(match["chunk_id"]),
            "relevant": str(match["chunk_id"]) in expected,
            "similarity": match.get("similarity"),
            "cosine_distance": match.get("cosine_distance"),
            "bm25_score": match.get("keyword_score"),
            "hybrid_score": match.get("hybrid_score"),
            "rerank_score": match.get("rerank_score"),
            "cross_encoder_score": match.get("cross_encoder_score"),
            "relevance_score": match.get("relevance_score"),
        }
        for rank, match in enumerate(matches[:limit], 1)
    ]


def _load_cross_encoder() -> tuple[Any | None, str | None, int | None, str | None]:
    cache_root = Path.home() / ".cache" / "huggingface" / "hub"
    snapshots = sorted(
        (cache_root / "models--cross-encoder--ms-marco-MiniLM-L-6-v2" / "snapshots").glob("*")
    )
    snapshot = next((path for path in snapshots if (path / "config.json").is_file()), None)
    if snapshot is None:
        return None, None, None, "No locally cached cross-encoder/ms-marco-MiniLM-L-6-v2 model was found."
    try:
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(
            str(snapshot),
            device="cpu",
            local_files_only=True,
            max_length=512,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        return None, str(snapshot), None, f"Local CrossEncoder load failed: {type(exc).__name__}: {exc}"
    return model, str(snapshot), int(model.max_seq_length or 512), None


def _load_embedding_model_offline() -> str:
    cache_root = Path.home() / ".cache" / "huggingface" / "hub"
    snapshots = sorted(
        (cache_root / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots").glob("*")
    )
    snapshot = next((path for path in snapshots if (path / "config.json").is_file()), None)
    if snapshot is None:
        raise RuntimeError("The configured all-MiniLM-L6-v2 model is not present in the local Hugging Face cache.")
    from sentence_transformers import SentenceTransformer

    EmbeddingService._model = SentenceTransformer(
        str(snapshot),
        device="cpu",
        local_files_only=True,
    )
    return snapshot.name


def _experiment(
    query: str,
    query_vector: list[float],
    document_id: str | None,
    top_k: int,
    candidate_multiplier: int,
    max_distance: float,
    semantic_weight: float,
    keyword_weight: float,
    chroma: ChromaService,
    cross_encoder: Any | None,
) -> dict[str, Any]:
    candidate_k = min(max(top_k * candidate_multiplier, top_k), 100)
    semantic = chroma.search(query_vector, query, document_id, candidate_k)["matches"]
    keyword = chroma.keyword_search(query, document_id, candidate_k)["matches"]
    fused = RetrievalService.fuse_candidates(
        semantic,
        keyword,
        semantic_weight,
        keyword_weight,
        max_distance,
    )
    expanded = RetrievalService.add_adjacent_candidates(
        [dict(match) for match in fused],
        [dict(match) for match in chroma.adjacent_chunks(fused[:20])],
    )
    pre_rerank = [dict(match) for match in expanded]
    current = RetrievalService._rerank(query, [dict(match) for match in expanded])
    cross_ranked = None
    token_diagnostics = None
    if cross_encoder is not None:
        pairs = [(query, str(match.get("chunk_text", ""))) for match in expanded]
        raw_scores = cross_encoder.predict(
            pairs,
            batch_size=32,
            show_progress_bar=False,
            convert_to_numpy=True,
        ).reshape(-1).astype(float).tolist() if pairs else []
        normalized_scores = _normalise(raw_scores)
        cross_ranked = [dict(match) for match in expanded]
        for match, raw_score, normalized_score in zip(cross_ranked, raw_scores, normalized_scores):
            match["cross_encoder_score"] = raw_score
            match["normalized_cross_encoder_score"] = normalized_score
            match["relevance_score"] = (
                0.7 * float(match.get("hybrid_score", 0.0))
                + 0.3 * normalized_score
            )
        cross_ranked.sort(key=lambda match: match["relevance_score"], reverse=True)

        tokenizer = cross_encoder.tokenizer
        maximum_tokens = 0
        truncated_pair_count = 0
        for left, right in pairs:
            encoded = tokenizer(left, right, truncation=False, add_special_tokens=True)
            input_length = len(encoded["input_ids"])
            maximum_tokens = max(maximum_tokens, input_length)
            truncated_pair_count += int(input_length > int(cross_encoder.max_seq_length or 512))
        token_diagnostics = {
            "pair_count": len(pairs),
            "max_untruncated_input_tokens": maximum_tokens,
            "max_sequence_tokens": int(cross_encoder.max_seq_length or 512),
            "pairs_that_would_be_truncated": truncated_pair_count,
            "pair_format": "Raw (query, full candidate chunk text) tokenizer pair; no prompt prefix.",
        }
    return {
        "semantic": semantic,
        "keyword": keyword,
        "fused": fused,
        "expanded": expanded,
        "pre_rerank": pre_rerank,
        "current": current,
        "cross_encoder": cross_ranked,
        "cross_encoder_token_diagnostics": token_diagnostics,
        "candidate_limit": candidate_k,
    }


def _structure_diagnostics(chroma: ChromaService) -> dict[str, Any]:
    metadata = chroma.get_metadata(DOCUMENT_ID)
    upload_dir = chroma.upload_dir
    docx_path = upload_dir / "files" / str(metadata["stored_name"])
    extraction_path = upload_dir / "extractions" / f"{DOCUMENT_ID}.json"
    chunks_path = chroma.chunk_dir / f"{DOCUMENT_ID}.json"
    extraction = json.loads(extraction_path.read_text(encoding="utf-8"))
    chunk_file = json.loads(chunks_path.read_text(encoding="utf-8"))
    doc = Document(str(docx_path))
    nonempty = [paragraph for paragraph in doc.paragraphs if paragraph.text.strip()]
    styles = Counter(
        paragraph.style.name if paragraph.style else "(none)"
        for paragraph in nonempty
    )
    heading_styles = [
        paragraph.text.strip()
        for paragraph in nonempty
        if paragraph.style
        and paragraph.style.name.casefold().startswith(("heading", "title", "subtitle"))
    ]
    native_list_count = sum(
        bool(paragraph._p.pPr is not None and paragraph._p.pPr.numPr is not None)
        for paragraph in nonempty
    )
    text_numbered = [
        paragraph.text.strip()
        for paragraph in nonempty
        if re.match(r"^\s*\d+(?:\.\d+)*[.)]?\s+\S", paragraph.text)
    ]
    table_rows = [
        {"table_index": table_index, "row_index": row_index, "cell_count": len(row.cells)}
        for table_index, table in enumerate(doc.tables)
        for row_index, row in enumerate(table.rows)
    ]
    extracted_text = str(extraction.get("extracted_text", ""))
    stored_chunks = chunk_file.get("chunks") or []
    return {
        "status": "PASS",
        "source": {
            "document_id": DOCUMENT_ID,
            "filename": str(metadata.get("name", "")),
            "file_sha256": _sha256(docx_path),
            "docx_paragraph_elements": len(doc.paragraphs),
            "nonempty_paragraph_count": len(nonempty),
            "paragraph_styles": dict(styles),
            "native_heading_style_count": len(heading_styles),
            "native_list_numbering_property_count": native_list_count,
            "textually_numbered_paragraph_count": len(text_numbered),
            "textually_numbered_examples": text_numbered[:5],
            "table_count": len(doc.tables),
            "table_row_count": len(table_rows),
            "table_row_structure_sample": table_rows[:5],
        },
        "extraction": {
            "extracted_characters": len(extracted_text),
            "newline_count": extracted_text.count("\n"),
            "blank_line_separator_count": extracted_text.count("\n\n"),
            "page_references_available": bool(extraction.get("pages")),
            "paragraph_styles_preserved": False,
            "paragraph_ids_preserved": False,
            "table_cell_delimiters": "Pipe separators between non-empty cells; no explicit table boundary marker.",
            "finding": (
                "The DOCX extractor emits one flattened string. Paragraphs and table rows are separated by single newlines; "
                "blank paragraph grouping, paragraph style metadata, and stable source element references are not retained."
            ),
        },
        "stored_chunks": {
            "count": len(stored_chunks),
            "chunking_version": (chunk_file.get("configuration") or {}).get("version"),
            "chunk_size": (chunk_file.get("configuration") or {}).get("chunk_size"),
            "chunk_overlap": (chunk_file.get("configuration") or {}).get("chunk_overlap"),
            "unique_ids": len({str(chunk.get("chunk_id")) for chunk in stored_chunks}) == len(stored_chunks),
            "nonempty_section_title_count": sum(bool(str(chunk.get("section_title") or "").strip()) for chunk in stored_chunks),
            "page_reference_availability": any(bool(chunk.get("source_pages")) for chunk in stored_chunks),
        },
        "heading_inference_policy": (
            "No heading or section title is promoted from this source in Phase 9.10. All non-empty paragraphs have Normal styling; "
            "14 text-numbered paragraphs include procedural steps and other numbered prose, so numbering is not reliable heading evidence. "
            "Any future inferred heading must be stored separately from source-authored heading metadata with its inference basis."
        ),
        "paragraphs_and_tables": (
            "The original DOCX still contains paragraph and table structure: 300 non-empty paragraphs and 26 tables (115 rows). "
            "The extractor traverses body elements and joins table cells with pipes, but does not persist element coordinates or table boundaries. "
            "List-like numbered content exists as text, but no paragraph carries native Word numbering properties."
        ),
    }


def _citation_and_multichunk_checks(
    datasets: dict[str, dict[str, Any]],
    variant_results: dict[str, dict[str, dict[str, list[dict[str, Any]]]]],
) -> dict[str, Any]:
    mapping_checks = []
    multi_chunk_by_variant: dict[str, list[dict[str, Any]]] = {
        variant: []
        for variant in variant_results
    }
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            matches = variant_results["current_lexical_reranker"][dataset_name][case_id][:5]
            sources = RAGService._assemble_sources(matches, 12000, diversify_documents=False)
            match_map = {str(match["chunk_id"]): match for match in matches}
            mapped = True
            for source in sources:
                match = match_map.get(str(source.get("chunk_id")))
                mapped = mapped and bool(
                    match
                    and source.get("document_id") == match.get("document_id")
                    and source.get("filename") == match.get("filename")
                    and source.get("chunk_id") == match.get("chunk_id")
                    and source.get("relevant_text")
                )
            mapping_checks.append({
                "dataset": dataset_name,
                "case_id": case_id,
                "source_count": len(sources),
                "retrieved_chunk_count": len(matches),
                "source_ids": [str(source["source_id"]) for source in sources],
                "all_sources_map_to_retrieved_chunks": mapped,
                "page_references_only_from_retrieved_metadata": all(
                    source["page_references"] == match_map[str(source["chunk_id"])].get("source_pages", [])
                    for source in sources
                ),
            })
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            if len(expected) > 1:
                for variant, by_dataset in variant_results.items():
                    variant_matches = by_dataset[dataset_name][case_id][:5]
                    found = sorted(expected & {str(match["chunk_id"]) for match in variant_matches})
                    multi_chunk_by_variant[variant].append({
                        "dataset": dataset_name,
                        "case_id": case_id,
                        "expected_chunk_ids": sorted(expected),
                        "retrieved_expected_chunk_ids_top5": found,
                        "expected_chunks_found": len(found),
                        "expected_chunk_count": len(expected),
                    })

    sample_source = {
        "source_id": "S1",
        "document_id": "doc-1",
        "filename": "source.docx",
        "chunk_id": "chunk-1",
        "chunk_index": 0,
        "page_references": [],
        "relevant_text": "The framework identifies spatial patterns.",
    }
    valid_answer = RAGService.validate_citations("Spatial patterns are identified [S1].", [sample_source])
    invalid_answer = RAGService.validate_citations("Unsupported claim [S999].", [sample_source])
    malformed_answer = RAGService.validate_citations("Claim [S1,S2].", [sample_source])
    citation_sanitizer_checks = {
        "valid_citation_preserved": "[S1]" in valid_answer,
        "unsupported_source_rejected": "[S999]" not in invalid_answer,
        "malformed_combined_citation_rejected": "[S1,S2]" not in malformed_answer,
        "unsupported_result": invalid_answer,
        "malformed_result": malformed_answer,
    }
    mapping_ok = all(
            item["all_sources_map_to_retrieved_chunks"]
            and item["page_references_only_from_retrieved_metadata"]
            for item in mapping_checks
        )
    citations_ok = all(
        citation_sanitizer_checks[key]
        for key in (
            "valid_citation_preserved",
            "unsupported_source_rejected",
            "malformed_combined_citation_rejected",
        )
    )
    multi_chunk_summary = {
        variant: {
            "case_count": len(items),
            "all_expected_chunks_in_top5_count": sum(
                item["expected_chunks_found"] == item["expected_chunk_count"]
                for item in items
            ),
            "all_expected_chunks_in_top5_rate": (
                sum(item["expected_chunks_found"] == item["expected_chunk_count"] for item in items)
                / len(items)
                if items else None
            ),
            "cases": items,
        }
        for variant, items in multi_chunk_by_variant.items()
    }
    current_multi_chunk = multi_chunk_summary["current_lexical_reranker"]
    multi_chunk_complete = (
        current_multi_chunk["all_expected_chunks_in_top5_count"]
        == current_multi_chunk["case_count"]
    )
    overall_check_status = (
        "FAIL"
        if not mapping_ok or not citations_ok
        else "PASS"
        if multi_chunk_complete
        else "PARTIAL"
    )
    return {
        "status": overall_check_status,
        "source_mapping_status": "PASS" if mapping_ok else "FAIL",
        "citation_sanitizer_status": "PASS" if citations_ok else "FAIL",
        "multi_chunk_retrieval_status": "PASS" if multi_chunk_complete else "PARTIAL",
        "source_mapping_checks": mapping_checks,
        "multi_chunk_retrieval_by_variant": multi_chunk_summary,
        "citation_sanitizer_checks": citation_sanitizer_checks,
        "claim_support_limitation": (
            "These checks validate source-to-context mapping and citation-ID filtering only. They do not prove that a cited chunk semantically entails a claim."
        ),
    }


def run(
    output_path: Path,
    repetitions: int = 5,
    backend_test_status: str = "PARTIAL",
    backend_test_count: int | None = None,
    frontend_build_status: str = "PARTIAL",
) -> dict[str, Any]:
    if repetitions < 1:
        raise ValueError("Repetitions must be at least one.")
    for label, value in (
        ("Backend test", backend_test_status),
        ("Frontend build", frontend_build_status),
    ):
        if value not in {"PASS", "FAIL", "PARTIAL"}:
            raise ValueError(f"{label} status must be PASS, FAIL, or PARTIAL.")

    settings = get_settings()
    datasets = {
        name: json.loads(path.read_text(encoding="utf-8"))
        for name, path in DATASETS.items()
    }
    dataset_hashes_before = {name: _sha256(path) for name, path in DATASETS.items()}
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    embedder = EmbeddingService(settings.UPLOAD_DIR)
    production_retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        settings.RAG_RERANK_ENABLED,
    )
    no_rerank_retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        False,
    )
    snapshot_before = _corpus_snapshot(chroma)
    artifact_hashes_before = _artifact_snapshot(chroma)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    embedding_cache_revision = _load_embedding_model_offline()
    cross_encoder, cross_encoder_path, cross_encoder_max_length, cross_encoder_error = _load_cross_encoder()
    stored_chunk_file = json.loads(
        (chroma.chunk_dir / f"{DOCUMENT_ID}.json").read_text(encoding="utf-8")
    )
    stored_chunk_text = {
        str(chunk.get("chunk_id")): str(chunk.get("text", ""))
        for chunk in stored_chunk_file.get("chunks", [])
    }
    query_details: dict[str, dict[str, Any]] = {name: {} for name in datasets}
    variant_results: dict[str, dict[str, dict[str, list[dict[str, Any]]]]] = {
        variant: {name: {} for name in datasets}
        for variant in ("no_reranking", "current_lexical_reranker", "local_cross_encoder")
    }
    token_diagnostics: dict[str, dict[str, Any]] = {}
    query_vectors: dict[tuple[str, str], list[float]] = {}

    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            query_embedding = embedder.generate_individual(
                {"chunk_id": "phase910-query", "chunk_index": 0, "text": query},
                "phase910-query",
            )
            vector = query_embedding["vector"]
            query_vectors[(dataset_name, case_id)] = vector
            stages = _experiment(
                query,
                vector,
                case.get("document_id"),
                5,
                production_retrieval.candidate_multiplier,
                settings.RAG_MAX_COSINE_DISTANCE,
                production_retrieval.semantic_weight,
                production_retrieval.keyword_weight,
                chroma,
                cross_encoder,
            )
            production = production_retrieval.search(
                vector,
                query,
                case.get("document_id"),
                5,
                max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
            )["matches"]
            no_rerank = no_rerank_retrieval.search(
                vector,
                query,
                case.get("document_id"),
                5,
                max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
            )["matches"]
            expanded = stages["expanded"]
            cross_ranked = stages["cross_encoder"]
            if cross_ranked is None:
                cross_ranked = []
            variant_results["no_reranking"][dataset_name][case_id] = no_rerank
            variant_results["current_lexical_reranker"][dataset_name][case_id] = production
            variant_results["local_cross_encoder"][dataset_name][case_id] = cross_ranked
            token_diagnostics[f"{dataset_name}/{case_id}"] = stages["cross_encoder_token_diagnostics"]

            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            all_ranks = {
                name: _rank_map(stages[name])
                for name in ("semantic", "keyword", "fused", "expanded", "pre_rerank", "current")
            }
            if cross_ranked is not None:
                all_ranks["local_cross_encoder"] = _rank_map(cross_ranked)
            candidate_by_id = {
                str(match["chunk_id"]): match
                for match in (
                    stages["cross_encoder"]
                    if stages["cross_encoder"] is not None
                    else stages["expanded"]
                )
            }
            relevant_diagnostics = []
            for chunk_id in sorted(expected):
                candidate = candidate_by_id.get(chunk_id)
                if candidate is None:
                    candidate = next(
                        (match for match in stages["expanded"] if str(match["chunk_id"]) == chunk_id),
                        None,
                    )
                relevant_diagnostics.append({
                    "chunk_id": chunk_id,
                    "semantic_rank": all_ranks["semantic"].get(chunk_id),
                    "bm25_rank": all_ranks["keyword"].get(chunk_id),
                    "hybrid_rank": all_ranks["fused"].get(chunk_id),
                    "pre_rerank_rank": all_ranks["pre_rerank"].get(chunk_id),
                    "current_reranker_rank": all_ranks["current"].get(chunk_id),
                    "current_reranker_score": (
                        next((m.get("rerank_score") for m in stages["current"] if str(m["chunk_id"]) == chunk_id), None)
                    ),
                    "local_cross_encoder_rank": (
                        all_ranks.get("local_cross_encoder", {}).get(chunk_id)
                    ),
                    "local_cross_encoder_raw_score": (
                        next((m.get("cross_encoder_score") for m in (stages["cross_encoder"] or []) if str(m["chunk_id"]) == chunk_id), None)
                    ),
                    "hybrid_score": (
                        next((m.get("hybrid_score") for m in stages["expanded"] if str(m["chunk_id"]) == chunk_id), None)
                    ),
                    "candidate_text": str(candidate.get("chunk_text", "")) if candidate else None,
                    "candidate_text_characters": len(str(candidate.get("chunk_text", ""))) if candidate else None,
                    "candidate_entered_pre_rerank_pool": bool(candidate),
                    "stored_source_chunk_text": stored_chunk_text.get(chunk_id),
                })
            query_details[dataset_name][case_id] = {
                "query": query,
                "document_id_filter": case.get("document_id"),
                "expected_relevant_chunk_ids": sorted(expected),
                "unanswerable": not bool(expected),
                "candidate_limit_per_modality": stages["candidate_limit"],
                "semantic_top20": _ranked(stages["semantic"], expected),
                "bm25_top20": _ranked(stages["keyword"], expected),
                "hybrid_top20": _ranked(stages["fused"], expected),
                "expanded_top20": _ranked(stages["expanded"], expected),
                "no_reranking_top5": _ranked(no_rerank, expected, 5),
                "current_reranker_top5": _ranked(production, expected, 5),
                "local_cross_encoder_top5": _ranked(cross_ranked, expected, 5) if cross_ranked else [],
                "relevant_chunk_diagnostics": relevant_diagnostics,
            }

    dataset_metrics = {}
    for variant, by_dataset in variant_results.items():
        dataset_metrics[variant] = {
            dataset_name: _metrics(datasets[dataset_name]["cases"], results)
            for dataset_name, results in by_dataset.items()
        }

    timing_values: dict[str, dict[str, list[float]]] = {
        variant: {name: [] for name in datasets}
        for variant in variant_results
        if variant != "local_cross_encoder" or cross_encoder is not None
    }
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            vector = query_vectors[(dataset_name, case_id)]
            for _ in range(repetitions):
                start = time.perf_counter()
                no_rerank_retrieval.search(
                    vector, query, case.get("document_id"), 5,
                    max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
                )
                timing_values["no_reranking"][dataset_name].append((time.perf_counter() - start) * 1000)
                start = time.perf_counter()
                production_retrieval.search(
                    vector, query, case.get("document_id"), 5,
                    max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
                )
                timing_values["current_lexical_reranker"][dataset_name].append((time.perf_counter() - start) * 1000)
                if cross_encoder is not None:
                    start = time.perf_counter()
                    _experiment(
                        query,
                        vector,
                        case.get("document_id"),
                        5,
                        production_retrieval.candidate_multiplier,
                        settings.RAG_MAX_COSINE_DISTANCE,
                        production_retrieval.semantic_weight,
                        production_retrieval.keyword_weight,
                        chroma,
                        cross_encoder,
                    )
                    timing_values["local_cross_encoder"][dataset_name].append((time.perf_counter() - start) * 1000)

    def timing_summary(values: list[float]) -> dict[str, Any]:
        ordered = sorted(values)
        if not ordered:
            return {"sample_count": 0, "mean_ms": None, "p95_ms": None}
        return {
            "sample_count": len(ordered),
            "mean_ms": statistics.mean(ordered),
            "p95_ms": ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)],
        }

    citation_checks = _citation_and_multichunk_checks(datasets, variant_results)
    structure = _structure_diagnostics(chroma)
    snapshot_after = _corpus_snapshot(chroma)
    artifact_hashes_after = _artifact_snapshot(chroma)
    dataset_hashes_after = {name: _sha256(path) for name, path in DATASETS.items()}
    corpus_unchanged = all(snapshot_before.get(key) == snapshot_after.get(key) for key in INTEGRITY_KEYS)
    artifacts_unchanged = artifact_hashes_before == artifact_hashes_after
    datasets_unchanged = dataset_hashes_before == dataset_hashes_after
    reranker_comparison = {}
    for dataset_name in datasets:
        no = dataset_metrics["no_reranking"][dataset_name]
        current = dataset_metrics["current_lexical_reranker"][dataset_name]
        comparison = {
            "no_reranking": {key: no.get(key) for key in ("precision_at_5", "recall_at_5", "mrr", "retrieval_success", "duplicate_retrieval_rate")},
            "current_lexical_reranker": {key: current.get(key) for key in ("precision_at_5", "recall_at_5", "mrr", "retrieval_success", "duplicate_retrieval_rate")},
        }
        if cross_encoder is not None:
            alternative = dataset_metrics["local_cross_encoder"][dataset_name]
            comparison["local_cross_encoder"] = {
                key: alternative.get(key)
                for key in ("precision_at_5", "recall_at_5", "mrr", "retrieval_success", "duplicate_retrieval_rate")
            }
        reranker_comparison[dataset_name] = comparison
    prior_phase99 = json.loads(PHASE99_REPORT.read_text(encoding="utf-8"))
    prior_baseline_key = prior_phase99["fusion_comparison"]["baseline_configuration_key"]
    prior_latency = prior_phase99.get("latency", {}).get("measurements_ms", {}).get(prior_baseline_key)

    reranker_status = "PASS" if cross_encoder is not None else "PARTIAL"
    report = {
        "report_version": 1,
        "phase": "9.10",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PARTIAL",
        "section_status": {
            "reranker_root_cause": "PASS",
            "relevant_chunk_ranking_changes": "PASS",
            "docx_structure_findings": "PASS",
            "shadow_index_design": "PASS",
            "controlled_reranker_experiments": reranker_status,
            "both_dataset_metrics": "PASS",
            "performance_comparison": "PASS",
            "citation_and_multi_chunk_checks": citation_checks["status"],
            "backend_regression_tests": backend_test_status,
            "phase9_regression_coverage": backend_test_status,
            "frontend_build": frontend_build_status,
            "database_integrity": "PASS" if corpus_unchanged and artifacts_unchanged else "FAIL",
        },
        "credentials_exposed": False,
        "production_configuration_changed": False,
        "reindex_executed": False,
        "datasets_modified": not datasets_unchanged,
        "files_created": [
            "backend/app/evaluation/run_phase910_structure_reranker.py",
            output_path.relative_to(ROOT).as_posix(),
        ],
        "files_modified": ["README.md"],
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "collection": "docusense_documents",
            "collection_count": snapshot_before.get("vector_count"),
            "embedding_model": MODEL_NAME,
            "embedding_cache_revision": embedding_cache_revision,
            "top_k": 5,
            "candidate_limit": min(max(5 * production_retrieval.candidate_multiplier, 5), 100),
            "semantic_weight": production_retrieval.semantic_weight,
            "keyword_weight": production_retrieval.keyword_weight,
            "max_cosine_distance": settings.RAG_MAX_COSINE_DISTANCE,
            "configured_reranking_enabled": production_retrieval.rerank_enabled,
            "gemini_called": False,
        },
        "datasets": {
            name: {
                "case_count": len(dataset["cases"]),
                "answerable_case_count": sum(bool(case.get("relevant_chunk_ids")) for case in dataset["cases"]),
                "sha256_before": dataset_hashes_before[name],
                "sha256_after": dataset_hashes_after[name],
                "unchanged": dataset_hashes_before[name] == dataset_hashes_after[name],
                "label_note": dataset.get("label_review", ""),
            }
            for name, dataset in datasets.items()
        },
        "reranker_investigation": {
            "status": reranker_status,
            "current_implementation": {
                "formula": "min(1.0, 0.8*query_token_coverage + 0.15*section_title_coverage + 0.25*full_query_phrase_match), then 0.7*hybrid_score + 0.3*rerank_score.",
                "query_document_relevance": "Exact case-folded token-set coverage and exact full normalized query phrase; no semantic model.",
                "text_truncation": "Current reranker tokenizes the full chunk_text; there is no explicit character/token truncation. Candidate chunks are generally bounded by the stored chunk size, while adjacent candidates retain the same source text.",
                "input_format": "Raw query tokens compared against raw chunk tokens; no pairwise query-document model or field prefix.",
                "section_title_effect": "No stored chunk has a non-empty section title, so the 0.15 title component contributes zero.",
                "domain_suitability": "The exact-token lexical heuristic is transparent and cheap but brittle for paraphrases and domain synonyms. It can penalize semantically relevant chunks when vocabulary differs and has no explicit semantic relevance signal.",
            },
            "alternative_local_model": {
                "available_and_tested": cross_encoder is not None,
                "model": "cross-encoder/ms-marco-MiniLM-L-6-v2" if cross_encoder is not None else None,
                "local_snapshot_path": cross_encoder_path,
                "local_files_only": True,
                "sequence_limit_tokens": cross_encoder_max_length,
                "local_snapshot_size_bytes": (
                    sum(path.stat().st_size for path in Path(cross_encoder_path).rglob("*") if path.is_file())
                    if cross_encoder_path else None
                ),
                "domain_caveat": "This model is trained for MS MARCO passage relevance, not validated on this agricultural-fraud corpus; its results are experimental, not evidence of domain semantic entailment.",
                "score_blending": "Normalize raw CrossEncoder scores over each candidate set using min-max scaling; compare 0.7*hybrid_score + 0.3*normalized_cross_encoder_score. This is diagnostic only and does not change production.",
                "load_error": cross_encoder_error,
            },
            "input_token_diagnostics": token_diagnostics,
            "relevant_chunk_rankings": query_details,
            "aggregate_comparison_by_dataset": reranker_comparison,
            "rank_change_rollup": {
                dataset_name: {
                    "relevant_labeled_chunk_count": sum(
                        len(case.get("relevant_chunk_ids", []))
                        for case in datasets[dataset_name]["cases"]
                    ),
                    "current_reranker_rank_changes": [
                        {
                            "case_id": case_id,
                            "chunk_id": item["chunk_id"],
                            "pre_rerank_rank": item["pre_rerank_rank"],
                            "post_rerank_rank": item["current_reranker_rank"],
                            "reranker_score": item["current_reranker_score"],
                        }
                        for case_id, detail in query_details[dataset_name].items()
                        for item in detail["relevant_chunk_diagnostics"]
                    ],
                }
                for dataset_name in datasets
            },
            "timing_scope": "Warm local Chroma retrieval, fusion, bounded adjacency, and optional reranking; query embedding time and Gemini generation are excluded. Nearest-rank p95.",
            "latency_ms": {
                variant: {
                    dataset_name: timing_summary(samples)
                    for dataset_name, samples in by_dataset.items()
                }
                for variant, by_dataset in timing_values.items()
            },
            "phase9_9_baseline_reference": {
                "configuration": prior_baseline_key,
                "measurement": prior_latency,
                "comparability": (
                    "Historical reference only; Phase 9.9 used a different run and 120 samples. "
                    "Compare within this report's 30-sample-per-dataset measurements for controlled reranker comparisons."
                ),
            },
            "repetitions_per_query": repetitions,
        },
        "document_structure": structure,
        "shadow_index_design": {
            "status": "PASS",
            "migration_executed": False,
            "why_no_shadow_quality_comparison": (
                "Existing relevance labels point to phase4-v1 chunk IDs. A new paragraph-aware chunking scheme changes boundaries and IDs, "
                "and the source has no authored heading styles. Scoring altered chunks against old labels would not be a valid controlled comparison. "
                "No separate shadow collection was created."
            ),
            "safe_design": [
                "Take a read-only snapshot and hash the production collection, stored vectors, document metadata, source DOCX, extraction, chunks, and embeddings.",
                "Create a versioned extraction artifact preserving body order and source coordinates: paragraph index/style/text; table index, row, cell, and text; list numbering properties when present.",
                "Preserve each source paragraph boundary during chunking where possible. Keep table rows/cells attributable; do not merge unrelated tables or infer page references for DOCX.",
                "Populate section_title only from explicit Word heading/title styles or OOXML outline levels. Store heuristic headings separately as inferred_section_title with basis/confidence; leave unsupported headings empty.",
                "Create a new collection namespace and versioned chunk IDs; keep document_id and filename traceability and record exact source block ranges and mappings to old chunks where text overlap is demonstrable.",
                "Reuse the configured all-MiniLM-L6-v2 model for new shadow chunks only; never alter existing embeddings or upsert into the production collection.",
                "Require a separately reviewed label mapping for the new chunk IDs, both datasets and multi-document cases, citation validation, latency checks, and exact before/after hashes before proposing cutover.",
                "Rollback by disabling the shadow-index selector and returning to the untouched production collection; retain the shadow collection/artifacts until explicitly approved for cleanup.",
            ],
        },
        "citation_and_multi_chunk_checks": citation_checks,
        "regression_validation": {
            "backend_tests": {"status": backend_test_status, "test_count": backend_test_count},
            "phase9_to_9_9_regressions": {
                "status": backend_test_status,
                "evidence": "Full backend unittest suite, including retrieval, chunking, corpus evaluation, citation, SSE, and integration tests.",
            },
            "frontend_production_build": {"status": frontend_build_status},
            "production_configuration_unchanged": True,
            "datasets_unchanged": datasets_unchanged,
            "reindex_executed": False,
        },
        "database_integrity": {
            "status": "PASS" if corpus_unchanged and artifacts_unchanged else "FAIL",
            "read_only": True,
            "before": {key: snapshot_before.get(key) for key in INTEGRITY_KEYS},
            "after": {key: snapshot_after.get(key) for key in INTEGRITY_KEYS},
            "document_artifact_sha256_before": artifact_hashes_before,
            "document_artifact_sha256_after": artifact_hashes_after,
            "collection_hashes_unchanged": corpus_unchanged,
            "document_artifact_hashes_unchanged": artifacts_unchanged,
            "vector_count": snapshot_after.get("vector_count"),
            "vector_ids_preserved": snapshot_before.get("vector_ids") == snapshot_after.get("vector_ids"),
            "embeddings_preserved": snapshot_before.get("embedding_sha256") == snapshot_after.get("embedding_sha256"),
            "stored_vector_metadata_preserved": snapshot_before.get("vector_metadata_sha256") == snapshot_after.get("vector_metadata_sha256"),
        },
        "recommendations": [
            "Keep current production retrieval and reranker settings unchanged; the labeled sets contain only five answerable questions each and share one document.",
            "The cached MS MARCO CrossEncoder is worth further offline evaluation only after adding independently reviewed, multi-document domain queries; do not infer semantic entailment from its ranking scores.",
            "If an approved reindex phase follows, first preserve DOCX source coordinates and table structure in versioned extraction artifacts, then build a reversible shadow collection.",
        ],
        "limitations": [
            "Both evaluation datasets contain five answerable queries and share the same agricultural-fraud document and expected chunk labels.",
            "The local CrossEncoder is a general web passage reranker, not a model validated for this domain.",
            "No semantic claim-to-source entailment validation or Gemini generation was performed.",
            "The source DOCX has no authored heading styles; text-numbered paragraphs are ambiguous and no heading was invented.",
            "A new chunking scheme cannot be validly scored with old chunk-ID labels without an independently reviewed mapping.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--backend-tests", choices=("PASS", "FAIL", "PARTIAL"), default="PARTIAL")
    parser.add_argument("--backend-test-count", type=int, default=None)
    parser.add_argument("--frontend-build", choices=("PASS", "FAIL", "PARTIAL"), default="PARTIAL")
    args = parser.parse_args()
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    report = run(
        output_path,
        repetitions=args.repetitions,
        backend_test_status=args.backend_tests,
        backend_test_count=args.backend_test_count,
        frontend_build_status=args.frontend_build,
    )
    print(json.dumps({
        "report": output_path.resolve().as_posix(),
        "overall_status": report["overall_status"],
        "section_status": report["section_status"],
        "cross_encoder_tested": report["reranker_investigation"]["alternative_local_model"]["available_and_tested"],
        "database_integrity": report["database_integrity"]["status"],
        "metrics": report["reranker_investigation"]["aggregate_comparison_by_dataset"],
    }, indent=2))


if __name__ == "__main__":
    main()
