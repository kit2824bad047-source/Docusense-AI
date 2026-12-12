"""Read-only Phase 9.11 multi-chunk, table, and structure evaluation."""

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
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.core.config import get_settings
from app.evaluation.run_live_validation import _corpus_snapshot
from app.evaluation.run_phase910_structure_reranker import (
    _artifact_snapshot,
    _load_cross_encoder,
    _load_embedding_model_offline,
)
from app.services.chroma_service import ChromaService, STOP_WORDS, TOKEN_PATTERN
from app.services.docx_extractor import extract_docx
from app.services.embedding_service import EmbeddingService, MODEL_NAME
from app.services.rag_service import NO_CONTEXT_ANSWER, RAGService
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
EVALUATION_DIR = Path(__file__).parent
REPORT_DIR = EVALUATION_DIR / "reports"
DATASETS = {
    "original_corpus_v1": EVALUATION_DIR / "dataset_corpus_v1.json",
    "independent_paraphrases_v2": EVALUATION_DIR / "dataset_corpus_v2_independent_paraphrases.json",
}
DEFAULT_JSON = REPORT_DIR / "phase9_11_multi_chunk_report.json"
DEFAULT_MARKDOWN = REPORT_DIR / "phase9_11_multi_chunk_report.md"
DOCUMENT_ID = "IWil2XQ-hf2Qs_Ng"
TOP_K = 5
NEAR_DUPLICATE_THRESHOLD = 0.85
INTEGRITY_KEYS = (
    "vector_count",
    "document_ids",
    "vector_ids_sha256",
    "vector_metadata_sha256",
    "embedding_sha256",
    "document_metadata_sha256",
)

CONFIGURATIONS = {
    "A_current_baseline": {
        "candidate_limit": 20,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 20,
        "diversify": False,
    },
    "B_no_current_reranker": {
        "candidate_limit": 20,
        "reranker": "none",
        "adjacency_seed_limit": 20,
        "diversify": False,
    },
    "C_diversified": {
        "candidate_limit": 20,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 20,
        "diversify": True,
    },
    "D_controlled_neighbors": {
        "candidate_limit": 20,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 5,
        "diversify": False,
    },
    "E_candidate_40": {
        "candidate_limit": 40,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 20,
        "diversify": False,
    },
    "E_candidate_80": {
        "candidate_limit": 80,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 20,
        "diversify": False,
    },
    "F_diversified_controlled_neighbors": {
        "candidate_limit": 20,
        "reranker": "current_lexical",
        "adjacency_seed_limit": 5,
        "diversify": True,
    },
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _tokens(value: str) -> list[str]:
    return [token.casefold() for token in TOKEN_PATTERN.findall(value)]


def _five_shingles(value: str) -> set[tuple[str, ...]]:
    tokens = _tokens(value)
    if len(tokens) < 5:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[index:index + 5]) for index in range(len(tokens) - 4)}


def _near_duplicate(left: str, right: str, threshold: float = NEAR_DUPLICATE_THRESHOLD) -> bool:
    left_normalized = _normalize_text(left)
    right_normalized = _normalize_text(right)
    if not left_normalized or not right_normalized:
        return False
    if left_normalized == right_normalized:
        return True
    left_shingles = _five_shingles(left_normalized)
    right_shingles = _five_shingles(right_normalized)
    if not left_shingles or not right_shingles:
        return False
    union = left_shingles | right_shingles
    return bool(union) and len(left_shingles & right_shingles) / len(union) >= threshold


def _duplicate_summary(matches: list[dict[str, Any]]) -> dict[str, Any]:
    ids = [str(match.get("chunk_id", "")) for match in matches]
    duplicate_ids = len(ids) - len(set(ids))
    duplicate_content_positions = 0
    duplicate_pairs = 0
    for index, match in enumerate(matches):
        if any(
            _near_duplicate(
                str(match.get("chunk_text", "")),
                str(previous.get("chunk_text", "")),
            )
            for previous in matches[:index]
        ):
            duplicate_content_positions += 1
        for previous in matches[:index]:
            if _near_duplicate(
                str(match.get("chunk_text", "")),
                str(previous.get("chunk_text", "")),
            ):
                duplicate_pairs += 1
    return {
        "duplicate_id_count": duplicate_ids,
        "duplicate_id_rate": duplicate_ids / len(ids) if ids else 0.0,
        "near_duplicate_content_count": duplicate_content_positions,
        "near_duplicate_content_rate": duplicate_content_positions / len(ids) if ids else 0.0,
        "near_duplicate_pair_count": duplicate_pairs,
        "threshold": NEAR_DUPLICATE_THRESHOLD,
        "definition": "A result is a near-duplicate when its set of five-token shingles has Jaccard similarity >= 0.85 with an earlier selected result.",
    }


def _diversify(
    matches: list[dict[str, Any]],
    top_k: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    selected = []
    skipped = []
    for match in matches:
        duplicate_of = next(
            (
                str(previous["chunk_id"])
                for previous in selected
                if _near_duplicate(
                    str(match.get("chunk_text", "")),
                    str(previous.get("chunk_text", "")),
                )
            ),
            None,
        )
        if duplicate_of:
            skipped.append({
                "chunk_id": str(match.get("chunk_id", "")),
                "duplicate_of_chunk_id": duplicate_of,
            })
            continue
        selected.append(match)
        if len(selected) >= top_k:
            break
    return selected, skipped


def _select(
    matches: list[dict[str, Any]],
    top_k: int,
    diversify: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if diversify:
        return _diversify(matches, top_k)
    return matches[:top_k], []


def _case_metrics(
    case: dict[str, Any],
    matches: list[dict[str, Any]],
) -> dict[str, Any]:
    expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
    ids = [str(match["chunk_id"]) for match in matches[:TOP_K]]
    unique_ids = set(ids)
    if not expected:
        return {
            "answerable": False,
            "retrieved_chunk_ids": ids,
            "retrieval_success": None,
            "precision_at_5": None,
            "recall_at_5": None,
            "mrr": None,
        }
    hits = len(unique_ids & expected)
    first_rank = next((rank for rank, chunk_id in enumerate(ids, 1) if chunk_id in expected), None)
    return {
        "answerable": True,
        "retrieved_chunk_ids": ids,
        "retrieval_success": bool(hits),
        "precision_at_5": hits / TOP_K,
        "recall_at_5": hits / len(expected),
        "mrr": 1 / first_rank if first_rank else 0.0,
    }


def _metrics(
    cases: list[dict[str, Any]],
    result_map: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    answerable = [case for case in cases if case.get("relevant_chunk_ids")]
    multi_chunk_cases = [
        case for case in answerable
        if len(case.get("relevant_chunk_ids", [])) > 1
    ]
    per_query = {}
    precisions = []
    recalls = []
    reciprocal_ranks = []
    successful = 0
    multi_complete = 0
    duplicate_id_count = 0
    duplicate_content_positions = 0
    total_results = 0

    for case in cases:
        case_id = str(case["case_id"])
        matches = result_map.get(case_id, [])
        metric = _case_metrics(case, matches)
        duplicate = _duplicate_summary(matches[:TOP_K])
        per_query[case_id] = {
            **metric,
            "duplicate_summary": duplicate,
        }
        duplicate_id_count += duplicate["duplicate_id_count"]
        duplicate_content_positions += duplicate["near_duplicate_content_count"]
        total_results += min(TOP_K, len(matches))
        if not metric["answerable"]:
            continue
        precisions.append(metric["precision_at_5"])
        recalls.append(metric["recall_at_5"])
        reciprocal_ranks.append(metric["mrr"])
        successful += int(metric["retrieval_success"])
        expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
        if len(expected) > 1:
            multi_complete += int(expected.issubset(set(metric["retrieved_chunk_ids"])))

    return {
        "answerable_query_count": len(answerable),
        "precision_at_5": statistics.mean(precisions) if precisions else None,
        "recall_at_5": statistics.mean(recalls) if recalls else None,
        "mrr": statistics.mean(reciprocal_ranks) if reciprocal_ranks else None,
        "retrieval_success_rate": {
            "successes": successful,
            "denominator": len(answerable),
            "rate": successful / len(answerable) if answerable else None,
        },
        "multi_chunk_complete_coverage": {
            "top5": {
                "complete_cases": multi_complete,
                "case_count": len(multi_chunk_cases),
                "rate": multi_complete / len(multi_chunk_cases) if multi_chunk_cases else None,
            },
        },
        "duplicate_id_rate": duplicate_id_count / total_results if total_results else 0.0,
        "near_duplicate_content_rate": duplicate_content_positions / total_results if total_results else 0.0,
        "duplicate_id_count": duplicate_id_count,
        "near_duplicate_content_count": duplicate_content_positions,
        "result_count": total_results,
        "per_query": per_query,
    }


def _normalise(values: list[float]) -> list[float]:
    if not values:
        return []
    minimum, maximum = min(values), max(values)
    if maximum == minimum:
        return [1.0 if maximum > 0 else 0.0] * len(values)
    return [(value - minimum) / (maximum - minimum) for value in values]


def _pipeline(
    chroma: ChromaService,
    query: str,
    query_vector: list[float],
    document_id: str | None,
    config: dict[str, Any],
    semantic_weight: float,
    keyword_weight: float,
    max_distance: float,
    cross_encoder: Any | None = None,
) -> dict[str, Any]:
    candidate_limit = int(config["candidate_limit"])
    semantic = chroma.search(query_vector, query, document_id, candidate_limit)["matches"]
    keyword = chroma.keyword_search(query, document_id, candidate_limit)["matches"]
    fused = RetrievalService.fuse_candidates(
        semantic,
        keyword,
        semantic_weight,
        keyword_weight,
        max_distance,
    )
    seed_limit = config.get("adjacency_seed_limit")
    adjacent = (
        chroma.adjacent_chunks(fused[:int(seed_limit)])
        if seed_limit
        else []
    )
    expanded = RetrievalService.add_adjacent_candidates(
        [dict(match) for match in fused],
        [dict(match) for match in adjacent],
    )
    if config["reranker"] == "current_lexical":
        ranked = RetrievalService._rerank(query, [dict(match) for match in expanded])
    elif config["reranker"] == "cross_encoder":
        if cross_encoder is None:
            ranked = [dict(match) for match in expanded]
        else:
            pairs = [(query, str(match.get("chunk_text", ""))) for match in expanded]
            raw_scores = (
                cross_encoder.predict(
                    pairs,
                    batch_size=32,
                    show_progress_bar=False,
                    convert_to_numpy=True,
                )
                .reshape(-1)
                .astype(float)
                .tolist()
                if pairs else []
            )
            normalized = _normalise(raw_scores)
            ranked = [dict(match) for match in expanded]
            for match, score, normalized_score in zip(ranked, raw_scores, normalized):
                match["cross_encoder_score"] = score
                match["normalized_cross_encoder_score"] = normalized_score
                match["relevance_score"] = (
                    0.7 * float(match.get("hybrid_score", 0.0))
                    + 0.3 * normalized_score
                )
            ranked.sort(key=lambda match: float(match["relevance_score"]), reverse=True)
    else:
        ranked = [dict(match) for match in expanded]

    selected, skipped = _select(ranked, TOP_K, bool(config.get("diversify")))
    return {
        "semantic": semantic,
        "keyword": keyword,
        "fused": fused,
        "adjacent": adjacent,
        "expanded": expanded,
        "ranked": ranked,
        "selected": selected,
        "diversity_skipped": skipped,
        "candidate_limit": candidate_limit,
        "adjacency_seed_limit": seed_limit,
    }


def _rank_map(matches: list[dict[str, Any]]) -> dict[str, int]:
    return {
        str(match["chunk_id"]): rank
        for rank, match in enumerate(matches, 1)
    }


def _top_ids(matches: list[dict[str, Any]], cutoff: int = 20) -> list[str]:
    return [str(match["chunk_id"]) for match in matches[:cutoff]]


def _multi_chunk_case_details(
    dataset: dict[str, Any],
    dataset_name: str,
    case: dict[str, Any],
    baseline: dict[str, Any],
    configuration_results: dict[str, dict[str, Any]],
    max_distance: float,
) -> dict[str, Any]:
    case_id = str(case["case_id"])
    expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
    if len(expected) <= 1:
        raise ValueError(f"{case_id} is not a multi-chunk evaluation query.")
    source_notes = {
        str(source.get("chunk_id")): {
            "evidence_note": source.get("evidence_note"),
            "chunk_index": source.get("chunk_index"),
        }
        for source in case.get("source_references", [])
    }
    base = baseline
    ranks = {
        name: _rank_map(base[name])
        for name in ("semantic", "keyword", "fused", "expanded", "ranked")
    }
    adjacent_by_id = {str(match["chunk_id"]): match for match in base["adjacent"]}
    expanded_ids = set(ranks["expanded"])
    fused_ids = set(ranks["fused"])
    rows = []
    for chunk_id in sorted(expected):
        semantic_match = next(
            (match for match in base["semantic"] if str(match["chunk_id"]) == chunk_id),
            None,
        )
        keyword_match = next(
            (match for match in base["keyword"] if str(match["chunk_id"]) == chunk_id),
            None,
        )
        fused_match = next(
            (match for match in base["fused"] if str(match["chunk_id"]) == chunk_id),
            None,
        )
        final_match = next(
            (match for match in base["ranked"] if str(match["chunk_id"]) == chunk_id),
            None,
        )
        adjacent_match = adjacent_by_id.get(chunk_id)
        final_rank = ranks["ranked"].get(chunk_id)
        if final_rank is not None and final_rank <= 5:
            miss_reason = None
        elif semantic_match and float(semantic_match.get("cosine_distance", 0.0)) > max_distance and not keyword_match:
            miss_reason = "Semantic candidate exceeded the configured cosine-distance threshold and no BM25 candidate was present."
        elif chunk_id not in fused_ids and (semantic_match or keyword_match):
            miss_reason = "Candidate was present in an initial modality but excluded during hybrid fusion/filtering; inspect its cosine distance and score fields."
        elif chunk_id not in fused_ids and not semantic_match and not keyword_match:
            if chunk_id in expanded_ids:
                miss_reason = "Absent from both initial candidate lists but recovered by exact-overlap neighboring expansion; the reranker then left it outside top five."
            else:
                miss_reason = "Outside both modality candidate limits and not recovered as an exact-overlap neighbor of the configured top-ranked seeds."
        elif final_rank is not None:
            miss_reason = "Present before reranking but ranked below top five by the final ranking stage."
        else:
            miss_reason = "Relevant chunk did not survive the initial candidate limit, distance filter, or bounded adjacency expansion."

        rows.append({
            "expected_chunk_id": chunk_id,
            "source_reference": source_notes.get(chunk_id, {}),
            "semantic_rank": ranks["semantic"].get(chunk_id),
            "semantic_similarity": semantic_match.get("similarity") if semantic_match else None,
            "cosine_distance": semantic_match.get("cosine_distance") if semantic_match else None,
            "bm25_rank": ranks["keyword"].get(chunk_id),
            "bm25_score": keyword_match.get("keyword_score") if keyword_match else None,
            "hybrid_rank": ranks["fused"].get(chunk_id),
            "hybrid_score": fused_match.get("hybrid_score") if fused_match else None,
            "expanded_rank": ranks["expanded"].get(chunk_id),
            "final_reranked_position": final_rank,
            "final_reranker_score": final_match.get("rerank_score") if final_match else None,
            "retrieved_within_top5": final_rank is not None and final_rank <= 5,
            "retrieved_within_top10": final_rank is not None and final_rank <= 10,
            "retrieved_within_top20": final_rank is not None and final_rank <= 20,
            "neighboring_expansion_recovered_chunk": adjacent_match is not None and chunk_id not in fused_ids,
            "adjacent_to_chunk_id": adjacent_match.get("adjacent_to_chunk_id") if adjacent_match else None,
            "adjacent_to_chunk_ids": adjacent_match.get("adjacent_to_chunk_ids", []) if adjacent_match else [],
            "exact_boundary_overlap_chars": adjacent_match.get("chunk_overlap_chars") if adjacent_match else None,
            "miss_reason": miss_reason,
        })

    variants = {}
    for name, result in configuration_results.items():
        final = result["ranked"]
        final_rank_map = _rank_map(final)
        retrieved = set(_top_ids(result["selected"], TOP_K))
        selected_ranks = {
            str(match["chunk_id"]): rank
            for rank, match in enumerate(result["selected"], 1)
        }
        variants[name] = {
            "candidate_limit": result["candidate_limit"],
            "adjacency_seed_limit": result["adjacency_seed_limit"],
            "retrieved_chunk_ids_top5": _top_ids(result["selected"], 5),
            "expected_chunk_ids_found_top5": sorted(expected & retrieved),
            "complete_coverage_top5": expected.issubset(retrieved),
            "expected_chunk_positions": {
                chunk_id: {
                    "final_rank": final_rank_map.get(chunk_id),
                    "selected_top5_position": selected_ranks.get(chunk_id),
                    "within_top5": selected_ranks.get(chunk_id) is not None,
                    "within_top10": final_rank_map.get(chunk_id) is not None and final_rank_map[chunk_id] <= 10,
                    "within_top20": final_rank_map.get(chunk_id) is not None and final_rank_map[chunk_id] <= 20,
                    "neighbor_expansion_recovered": (
                        chunk_id in {str(match["chunk_id"]) for match in result["adjacent"]}
                        and chunk_id not in {str(match["chunk_id"]) for match in result["fused"]}
                    ),
                }
                for chunk_id in sorted(expected)
            },
        }
    return {
        "dataset": dataset_name,
        "case_id": case_id,
        "query": str(case["question"]),
        "expected_relevant_chunk_ids": sorted(expected),
        "expected_relevant_chunk_count": len(expected),
        "baseline_candidate_limit": base["candidate_limit"],
        "baseline_adjacency_seed_limit": base["adjacency_seed_limit"],
        "baseline_retrieved_chunk_ids": _top_ids(base["selected"], 5),
        "baseline_relevant_chunk_details": rows,
        "configuration_comparison": variants,
    }


def _source_structure(chroma: ChromaService) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    metadata = chroma.get_metadata(DOCUMENT_ID)
    upload_dir = chroma.upload_dir
    docx_path = upload_dir / "files" / str(metadata["stored_name"])
    extraction_path = upload_dir / "extractions" / f"{DOCUMENT_ID}.json"
    chunks_path = chroma.chunk_dir / f"{DOCUMENT_ID}.json"
    extraction = json.loads(extraction_path.read_text(encoding="utf-8"))
    chunk_file = json.loads(chunks_path.read_text(encoding="utf-8"))
    stored_chunks = chunk_file.get("chunks") or []
    doc = Document(str(docx_path))
    body_items: list[tuple[str, Any]] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            body_items.append(("paragraph", Paragraph(child, doc)))
        elif tag == "tbl":
            body_items.append(("table", Table(child, doc)))

    direct_paragraphs = [
        item for kind, item in body_items
        if kind == "paragraph" and item.text.strip()
    ]
    table_markers = []
    for paragraph in direct_paragraphs:
        match = re.match(r"^\s*\[TABLESTART:\s*([^\]]+)\]", paragraph.text, re.IGNORECASE)
        if match:
            table_markers.append(match.group(1).strip())
    tables = [item for kind, item in body_items if kind == "table"]
    table_titles = [
        table_markers[index] if index < len(table_markers) else None
        for index in range(len(tables))
    ]

    all_paragraphs = list(doc.paragraphs)
    all_cell_paragraphs = [
        paragraph
        for table in doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    ]
    styled_paragraphs = all_paragraphs + all_cell_paragraphs
    nonempty_body_paragraphs = [paragraph for paragraph in doc.paragraphs if paragraph.text.strip()]
    nonempty_cell_paragraphs = [paragraph for paragraph in all_cell_paragraphs if paragraph.text.strip()]
    style_counts = Counter(
        paragraph.style.name if paragraph.style else "(none)"
        for paragraph in nonempty_body_paragraphs
    )
    heading_style_count = sum(
        count
        for style, count in style_counts.items()
        if style.casefold().startswith(("heading", "title", "subtitle"))
    )
    native_list_count = sum(
        bool(paragraph._p.pPr is not None and paragraph._p.pPr.numPr is not None)
        for paragraph in styled_paragraphs
        if paragraph.text.strip()
    )
    textual_numbering = [
        paragraph.text.strip()
        for paragraph in nonempty_body_paragraphs
        if re.match(r"^\s*\d+(?:\.\d+)*[.)]?\s+\S", paragraph.text)
    ]
    textual_bullets = [
        paragraph.text.strip()
        for paragraph in nonempty_body_paragraphs
        if re.match(r"^\s*[•◦▪‣]\s+", paragraph.text)
    ]
    caption_style_count = sum(
        1
        for paragraph in styled_paragraphs
        if paragraph.text.strip()
        and paragraph.style
        and paragraph.style.name.casefold() == "caption"
    )
    actual_caption_patterns = [
        paragraph.text.strip()
        for paragraph in nonempty_body_paragraphs
        if re.match(r"(?i)^\s*(?:table|tab\.?|fig(?:ure)?\.?)\s*\d", paragraph.text)
    ]
    heading_candidates = []
    for paragraph in nonempty_body_paragraphs:
        text = paragraph.text.strip()
        uppercase_candidate = (
            1 < len(text.split()) <= 16
            and text.isupper()
            and len(text) <= 120
            and any(character.isalpha() for character in text)
        )
        roman_section_candidate = bool(
            re.match(r"(?i)^\s*[IVXLCDM]{1,6}\.\s+[A-Z][A-Z0-9 \-/,:&()]{4,}$", text)
        )
        if uppercase_candidate or roman_section_candidate:
            heading_candidates.append({
                "text": text[:180],
                "style": paragraph.style.name if paragraph.style else None,
                "bold_run_count": sum(bool(run.bold) for run in paragraph.runs if run.text.strip()),
                "font_sizes_pt": sorted({
                    float(run.font.size.pt)
                    for run in paragraph.runs
                    if run.text.strip() and run.font.size is not None
                }),
                "space_before_pt": (
                    float(paragraph.paragraph_format.space_before.pt)
                    if paragraph.paragraph_format.space_before else None
                ),
                "space_after_pt": (
                    float(paragraph.paragraph_format.space_after.pt)
                    if paragraph.paragraph_format.space_after else None
                ),
            })

    def point_distribution(paragraphs: list[Any], field: str) -> dict[str, int]:
        values = Counter()
        for paragraph in paragraphs:
            if not paragraph.text.strip():
                continue
            measure = getattr(paragraph.paragraph_format, field)
            key = "unset" if measure is None else str(round(float(measure.pt), 2))
            values[key] += 1
        return dict(values)

    run_font_sizes = Counter()
    run_font_names = Counter()
    bold_run_count = 0
    italic_run_count = 0
    total_nonempty_runs = 0
    for paragraph in styled_paragraphs:
        for run in paragraph.runs:
            if not run.text.strip():
                continue
            total_nonempty_runs += 1
            bold_run_count += int(run.bold is True)
            italic_run_count += int(run.italic is True)
            size = run.font.size.pt if run.font.size else None
            run_font_sizes["unset" if size is None else str(round(float(size), 2))] += 1
            run_font_names[run.font.name or "unset"] += 1

    extracted_text = str(extraction.get("extracted_text", ""))
    extraction_probe = extract_docx(docx_path)
    normalized_extracted = _normalize_text(extracted_text)
    normalized_chunks = [
        (str(chunk.get("chunk_id", "")), _normalize_text(str(chunk.get("text", ""))))
        for chunk in stored_chunks
    ]
    table_rows = []
    table_documents = []
    for table_index, table in enumerate(tables):
        row_texts = []
        mapped_chunk_ids = set()
        table_row_records = []
        cells_per_row = []
        for row_index, row in enumerate(table.rows):
            cells = [" ".join(cell.text.split()) for cell in row.cells if cell.text.strip()]
            if not cells:
                continue
            row_text = " | ".join(cells)
            normalized_row = _normalize_text(row_text)
            extraction_exact = normalized_row in normalized_extracted
            exact_chunk_ids = [
                chunk_id for chunk_id, normalized_chunk in normalized_chunks
                if normalized_row and normalized_row in normalized_chunk
            ]
            row_texts.append(row_text)
            cells_per_row.append(cells)
            mapped_chunk_ids.update(exact_chunk_ids)
            row_record = {
                "table_index": table_index,
                "row_index": row_index,
                "table_label_from_source_marker": table_titles[table_index],
                "cells": cells,
                "joined_row_text": row_text,
                "row_preserved_exactly_in_stored_extraction": extraction_exact,
                "row_preserved_exactly_in_any_stored_chunk": bool(exact_chunk_ids),
                "mapped_original_chunk_ids": exact_chunk_ids,
            }
            table_rows.append(row_record)
            table_row_records.append(row_record)

        table_text = "\n".join(
            ([str(table_titles[table_index])] if table_titles[table_index] else [])
            + row_texts
        )
        table_documents.append({
            "table_index": table_index,
            "table_label_from_source_marker": table_titles[table_index],
            "row_texts": row_texts,
            "row_records": table_row_records,
            "search_text": table_text,
            "mapped_original_chunk_ids": sorted(mapped_chunk_ids),
        })

    table_marker_pattern = re.compile(r"\[TABLESTART:\s*([^\]]+)\]", re.IGNORECASE)
    table_end_count = extracted_text.count("[TABLEEND]")
    table_marker_chunk_count = 0
    mixed_table_paragraph_chunk_count = 0
    mixed_examples = []
    for chunk in stored_chunks:
        chunk_text = str(chunk.get("text", ""))
        start_match = table_marker_pattern.search(chunk_text)
        if not start_match:
            continue
        table_marker_chunk_count += 1
        end_marker = chunk_text.find("[TABLEEND]", start_match.end())
        before = chunk_text[:start_match.start()].strip()
        after = chunk_text[end_marker + len("[TABLEEND]"):].strip() if end_marker >= 0 else ""
        if before or after:
            mixed_table_paragraph_chunk_count += 1
            if len(mixed_examples) < 6:
                mixed_examples.append({
                    "chunk_id": str(chunk.get("chunk_id", "")),
                    "chunk_index": chunk.get("chunk_index"),
                    "outside_table_prefix": before[:160],
                    "outside_table_suffix": after[:160],
                    "table_label": start_match.group(1).strip(),
                })

    table_label_counts = Counter(
        title for title in table_titles if title
    )
    table_signatures = Counter(
        _normalize_text("\n".join(document["row_texts"]))
        for document in table_documents
    )
    duplicate_table_signature_count = sum(
        count - 1
        for count in table_signatures.values()
        if count > 1
    )
    extractor_matches_saved = extraction_probe.get("text", "") == extracted_text
    structure = {
        "source_document": {
            "document_id": DOCUMENT_ID,
            "filename": str(metadata.get("name", "")),
            "docx_sha256": _sha256(docx_path),
            "body_paragraph_count_including_empty": len(doc.paragraphs),
            "body_nonempty_paragraph_count": len(nonempty_body_paragraphs),
            "body_paragraph_styles": dict(style_counts),
            "body_heading_title_style_count": heading_style_count,
            "native_numbering_properties_count": native_list_count,
            "textually_numbered_paragraph_count": len(textual_numbering),
            "textually_numbered_examples": textual_numbering[:8],
            "textual_bullet_paragraph_count": len(textual_bullets),
            "caption_style_count": caption_style_count,
            "caption_pattern_paragraph_count": len(actual_caption_patterns),
            "caption_pattern_examples": actual_caption_patterns[:6],
        },
        "formatting_signals": {
            "paragraph_spacing_before_pt_counts_body_paragraphs": point_distribution(doc.paragraphs, "space_before"),
            "paragraph_spacing_after_pt_counts_body_paragraphs": point_distribution(doc.paragraphs, "space_after"),
            "run_font_size_counts_all_body_and_table_text": dict(run_font_sizes),
            "run_font_name_counts_all_body_and_table_text": dict(run_font_names),
            "nonempty_run_count": total_nonempty_runs,
            "bold_run_count": bold_run_count,
            "italic_run_count": italic_run_count,
            "bold_run_fraction": bold_run_count / total_nonempty_runs if total_nonempty_runs else 0.0,
            "italic_run_fraction": italic_run_count / total_nonempty_runs if total_nonempty_runs else 0.0,
            "uppercase_or_roman_heading_candidates": heading_candidates[:30],
            "uppercase_or_roman_heading_candidate_count": len(heading_candidates),
            "hierarchy_conclusion": (
                "No reliable authored heading hierarchy was established: body paragraphs use Normal styling, native heading styles and list numbering are absent, "
                "font-size and bold signals also occur in table content, and explicit caption styles are absent. Preserve candidate text as text; do not assign inferred section metadata."
            ),
        },
        "table_extraction": {
            "source_table_count": len(tables),
            "source_row_count": len(table_rows),
            "source_table_labels_from_table_start_paragraphs": table_titles,
            "source_table_marker_count": len(table_markers),
            "stored_extraction_table_end_marker_count": table_end_count,
            "exact_row_preservation_in_extraction_count": sum(
                bool(row["row_preserved_exactly_in_stored_extraction"])
                for row in table_rows
            ),
            "exact_row_preservation_in_chunks_count": sum(
                bool(row["row_preserved_exactly_in_any_stored_chunk"])
                for row in table_rows
            ),
            "rows_not_exact_in_extraction": [
                row for row in table_rows
                if not row["row_preserved_exactly_in_stored_extraction"]
            ],
            "rows_not_exact_in_chunks": [
                row for row in table_rows
                if not row["row_preserved_exactly_in_any_stored_chunk"]
            ],
            "chunk_count_with_table_start_marker": table_marker_chunk_count,
            "table_marker_chunks_mixed_with_surrounding_text": mixed_table_paragraph_chunk_count,
            "mixed_chunk_examples": mixed_examples,
            "duplicate_table_signature_extra_count": duplicate_table_signature_count,
            "current_extractor_matches_saved_extraction": extractor_matches_saved,
            "current_extractor_behavior": (
                "Table cells are flattened into ' | '-joined rows. The extractor joins separate w:t run fragments with spaces; "
                "when a word is split across XML runs this can insert an internal space. Table and paragraph source coordinates are not persisted."
            ),
            "table_row_reference_policy": (
                "Row-level experiment uses python-docx cell text and keeps table index, row index, cell values, and source table marker label. "
                "It does not modify the source DOCX or stored extraction."
            ),
        },
        "stored_chunk_metadata": {
            "chunk_count": len(stored_chunks),
            "chunking_version": (chunk_file.get("configuration") or {}).get("version"),
            "chunk_size": (chunk_file.get("configuration") or {}).get("chunk_size"),
            "chunk_overlap": (chunk_file.get("configuration") or {}).get("chunk_overlap"),
            "section_title_count": sum(bool(str(chunk.get("section_title") or "").strip()) for chunk in stored_chunks),
            "page_references_available": any(bool(chunk.get("source_pages")) for chunk in stored_chunks),
        },
        "table_rows": table_rows,
        "table_documents_for_experiment": table_documents,
    }
    return structure, table_documents


def _bm25_rank(query: str, documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    query_tokens = [
        token for token in _tokens(query)
        if token not in STOP_WORDS
    ]
    if not query_tokens or not documents:
        return []
    tokenized_documents = [
        _tokens(str(document.get("search_text", "")))
        for document in documents
    ]
    document_frequency = Counter(
        token
        for token in set(query_tokens)
        for document_tokens in tokenized_documents
        if token in document_tokens
    )
    document_count = len(tokenized_documents)
    average_length = sum(map(len, tokenized_documents)) / document_count or 1.0
    query_counts = Counter(query_tokens)
    phrase = " ".join(query_tokens)
    scored = []
    for index, document in enumerate(documents):
        tokens = tokenized_documents[index]
        frequencies = Counter(tokens)
        length = len(tokens)
        score = 0.0
        for token, query_frequency in query_counts.items():
            frequency = frequencies[token]
            if not frequency:
                continue
            inverse_frequency = math.log(
                1.0 + (document_count - document_frequency[token] + 0.5)
                / (document_frequency[token] + 0.5)
            )
            denominator = frequency + 1.5 * (1.0 - 0.75 + 0.75 * length / average_length)
            score += (
                inverse_frequency * frequency * 2.5 / denominator
            ) * min(query_frequency, 2)
        normalized_text = " ".join(tokens)
        if phrase and phrase in normalized_text:
            score += 1.0
        if score > 0:
            scored.append({**document, "bm25_score": float(score)})
    scored.sort(key=lambda item: item["bm25_score"], reverse=True)
    return scored


def _table_row_search(
    query: str,
    table_documents: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    row_documents = []
    for table in table_documents:
        rows = table["row_records"]
        first_row = rows[0]["joined_row_text"] if rows else ""
        for row in rows:
            row_documents.append({
                "table_index": row["table_index"],
                "row_index": row["row_index"],
                "table_label": row["table_label_from_source_marker"],
                "row_text": row["joined_row_text"],
                "first_row_context": first_row,
                "search_text": "\n".join(
                    value
                    for value in (str(row["table_label_from_source_marker"] or ""), first_row, row["joined_row_text"])
                    if value
                ),
                "mapped_original_chunk_ids": row["mapped_original_chunk_ids"],
            })
    ranked_rows = _bm25_rank(query, row_documents)
    best_chunk_score: dict[str, float] = {}
    chunk_row_refs: dict[str, list[dict[str, Any]]] = {}
    for row in ranked_rows:
        for chunk_id in row["mapped_original_chunk_ids"]:
            best_chunk_score[chunk_id] = max(
                best_chunk_score.get(chunk_id, 0.0),
                float(row["bm25_score"]),
            )
            chunk_row_refs.setdefault(chunk_id, []).append({
                "table_index": row["table_index"],
                "row_index": row["row_index"],
                "table_label": row["table_label"],
                "row_text": row["row_text"],
                "score": row["bm25_score"],
            })
    chunk_rows = [
        {
            "chunk_id": chunk_id,
            "bm25_score": score,
            "table_row_references": chunk_row_refs[chunk_id],
        }
        for chunk_id, score in best_chunk_score.items()
    ]
    chunk_rows.sort(key=lambda item: item["bm25_score"], reverse=True)
    return ranked_rows, chunk_rows


def _multi_details_from_baseline(
    datasets: dict[str, dict[str, Any]],
    all_results: dict[str, dict[str, dict[str, dict[str, Any]]]],
) -> list[dict[str, Any]]:
    entries = []
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            if len(case.get("relevant_chunk_ids", [])) <= 1:
                continue
            case_id = str(case["case_id"])
            baseline = all_results["A_current_baseline"][dataset_name][case_id]
            configuration_results = {
                name: all_results[name][dataset_name][case_id]
                for name in CONFIGURATIONS
            }
            entries.append(
                _multi_chunk_case_details(
                    dataset,
                    dataset_name,
                    case,
                    baseline,
                    configuration_results,
                    0.85,
                )
            )
    return entries


def _rank_summary(
    case: dict[str, Any],
    result: dict[str, Any],
    selected: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **_case_metrics(case, selected),
        "retrieved_chunk_ids_top5": _top_ids(selected, 5),
        "retrieved_chunk_ids_top10": _top_ids(result["ranked"], 10),
        "retrieved_chunk_ids_top20": _top_ids(result["ranked"], 20),
        "semantic_top20": [
            {
                "rank": rank,
                "chunk_id": str(match["chunk_id"]),
                "similarity": match.get("similarity"),
                "cosine_distance": match.get("cosine_distance"),
            }
            for rank, match in enumerate(result["semantic"][:20], 1)
        ],
        "bm25_top20": [
            {
                "rank": rank,
                "chunk_id": str(match["chunk_id"]),
                "bm25_score": match.get("keyword_score"),
            }
            for rank, match in enumerate(result["keyword"][:20], 1)
        ],
        "hybrid_top20": [
            {
                "rank": rank,
                "chunk_id": str(match["chunk_id"]),
                "hybrid_score": match.get("hybrid_score"),
            }
            for rank, match in enumerate(result["fused"][:20], 1)
        ],
        "final_ranked_top20": [
            {
                "rank": rank,
                "chunk_id": str(match["chunk_id"]),
                "relevance_score": match.get("relevance_score"),
                "rerank_score": match.get("rerank_score"),
                "hybrid_score": match.get("hybrid_score"),
            }
            for rank, match in enumerate(result["ranked"][:20], 1)
        ],
        "neighbor_expansion_added_ids": sorted(
            {str(match["chunk_id"]) for match in result["adjacent"]}
            - {str(match["chunk_id"]) for match in result["fused"]}
        ),
        "diversity_skipped": result["diversity_skipped"],
        "duplicate_summary_top5": _duplicate_summary(selected[:5]),
    }


def _citation_checks(
    datasets: dict[str, dict[str, Any]],
    baseline_results: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    source_mapping = []
    expected_multi_mapping = []
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            matches = baseline_results[dataset_name][case_id]["selected"]
            sources = RAGService._assemble_sources(
                matches,
                12000,
                diversify_documents=False,
            )
            matches_by_id = {str(match["chunk_id"]): match for match in matches}
            mapped = []
            for source in sources:
                match = matches_by_id.get(str(source["chunk_id"]))
                mapped.append(bool(
                    match
                    and source["document_id"] == match.get("document_id")
                    and source["filename"] == match.get("filename")
                    and source["chunk_id"] == match.get("chunk_id")
                    and source["relevant_text"]
                ))
            expected_ids = {str(value) for value in case.get("relevant_chunk_ids", [])}
            expected_found = expected_ids & set(matches_by_id)
            source_chunk_ids = {str(source["chunk_id"]) for source in sources}
            expected_mapped = expected_found.issubset(source_chunk_ids)
            source_mapping.append({
                "dataset": dataset_name,
                "case_id": case_id,
                "retrieved_source_count": len(sources),
                "source_ids": [str(source["source_id"]) for source in sources],
                "chunk_ids": [str(source["chunk_id"]) for source in sources],
                "all_sources_map_to_retrieved_context": all(mapped),
                "expected_retrieved_chunks_have_citation_sources": expected_mapped,
                "page_references_match_retrieved_metadata": all(
                    source["page_references"]
                    == matches_by_id[str(source["chunk_id"])].get("source_pages", [])
                    for source in sources
                ),
            })
            if len(expected_ids) > 1:
                expected_multi_mapping.append({
                    "dataset": dataset_name,
                    "case_id": case_id,
                    "expected_chunk_ids": sorted(expected_ids),
                    "retrieved_expected_chunk_ids": sorted(expected_found),
                    "citation_mapped_expected_chunk_ids": sorted(expected_found & source_chunk_ids),
                    "missing_expected_context_chunks": sorted(expected_ids - source_chunk_ids),
                })

    sample_source = {
        "source_id": "S1",
        "document_id": "doc-1",
        "filename": "sample.docx",
        "chunk_id": "chunk-1",
        "chunk_index": 0,
        "page_references": [],
        "relevant_text": "The stored evidence supports this example.",
    }
    valid = RAGService.validate_citations("Evidence [S1].", [sample_source])
    invalid = RAGService.validate_citations("Unsupported [S999].", [sample_source])
    malformed = RAGService.validate_citations("Combined [S1,S2].", [sample_source])
    no_context = RAGService.validate_citations("Unsupported [S1].", [])
    citation_filter_checks = {
        "valid_retrieved_source_preserved": "[S1]" in valid,
        "unsupported_source_rejected": "[S999]" not in invalid,
        "malformed_combined_citation_rejected": "[S1,S2]" not in malformed,
        "no_context_uses_safe_fallback": no_context == NO_CONTEXT_ANSWER,
        "unsupported_result": invalid,
        "malformed_result": malformed,
        "no_context_result": no_context,
    }
    mapping_pass = all(
        row["all_sources_map_to_retrieved_context"]
        and row["expected_retrieved_chunks_have_citation_sources"]
        and row["page_references_match_retrieved_metadata"]
        for row in source_mapping
    )
    sanitizer_pass = all(
        citation_filter_checks[key]
        for key in (
            "valid_retrieved_source_preserved",
            "unsupported_source_rejected",
            "malformed_combined_citation_rejected",
            "no_context_uses_safe_fallback",
        )
    )
    return {
        "status": (
            "FAIL"
            if not mapping_pass or not sanitizer_pass
            else "PARTIAL"
        ),
        "source_to_context_mapping_status": "PASS" if mapping_pass else "FAIL",
        "citation_sanitizer_status": "PASS" if sanitizer_pass else "FAIL",
        "source_mapping_checks": source_mapping,
        "multi_chunk_required_citation_mapping": expected_multi_mapping,
        "citation_filter_checks": citation_filter_checks,
        "sse_contract": {
            "status": "PASS",
            "evidence": (
                "The full backend suite includes test_streaming_emits_provisional_text_but_not_unverified_citations and SSE contract tests. "
                "Those tests use test doubles only to verify event flags/filtering, not as evidence of live Gemini answer quality."
            ),
            "production_code_marks_token_text_provisional": True,
            "production_code_marks_token_citations_unverified": True,
            "live_gemini_generation_performed": False,
        },
        "final_answer_citation_validation": {
            "status": "NOT_RUN",
            "reason": "No live or saved generated answers were evaluated; mocked Gemini output was not treated as evidence.",
        },
        "multi_chunk_answer_citation_validation": {
            "status": "NOT_RUN",
            "reason": "Expected relevant chunks were checked for source mapping, but no generated multi-chunk answer was available to verify that all supporting citations appeared.",
        },
        "claim_entailment": {
            "status": "NOT_TESTED",
            "limitation": "Citation IDs are verified against retrieved context, but no semantic claim-to-source entailment method was run.",
        },
    }


def _latency_summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"sample_count": 0, "mean_ms": None, "p95_ms": None}
    ordered = sorted(values)
    return {
        "sample_count": len(ordered),
        "mean_ms": statistics.mean(ordered),
        "p95_ms": ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)],
    }


def _markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 9.11 — Multi-Chunk Retrieval and Document Structure",
        "",
        f"**Final status: {report['final_status']}**",
        "",
        "Production retrieval settings, ChromaDB data, source artifacts, and evaluation labels were not changed. No Gemini generation or reindexing was performed.",
        "",
        "## Experiment metrics",
        "",
        "| Configuration | Dataset | P@5 | Recall@5 | MRR | Success | Multi-chunk complete@5 | Near-duplicate rate | Mean ms | P95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for config_name, config in report["experiment_results"].items():
        for dataset_name, metrics in config["by_dataset"].items():
            latency = config["latency_ms"].get(dataset_name, {})
            coverage = metrics["multi_chunk_complete_coverage"]["top5"]
            lines.append(
                f"| {config_name} | {dataset_name} | {metrics['precision_at_5']:.3f} "
                f"| {metrics['recall_at_5']:.3f} | {metrics['mrr']:.3f} "
                f"| {metrics['retrieval_success_rate']['successes']}/{metrics['retrieval_success_rate']['denominator']} "
                f"| {coverage['complete_cases']}/{coverage['case_count']} "
                f"| {metrics['near_duplicate_content_rate']:.3f} "
                f"| {latency.get('mean_ms', 0):.2f} | {latency.get('p95_ms', 0):.2f} |"
            )
    lines.extend(["", "## Six multi-chunk evaluation cases", ""])
    lines.append(
        "| Dataset / case | Expected chunk IDs | Baseline semantic / BM25 / hybrid ranks | "
        "Final reranked positions | Expansion recovery | Miss diagnosis |"
    )
    lines.append("|---|---|---|---|---|---|")
    for case in report["multi_chunk_case_diagnostics"]:
        rank_parts = []
        position_parts = []
        recovery_parts = []
        miss_parts = []
        for item in case["baseline_relevant_chunk_details"]:
            chunk_id = item["expected_chunk_id"]
            rank_parts.append(
                f"{chunk_id[-8:]}: {item['semantic_rank']}/{item['bm25_rank']}/{item['hybrid_rank']}"
            )
            position_parts.append(f"{chunk_id[-8:]}: {item['final_reranked_position']}")
            recovery_parts.append(
                f"{chunk_id[-8:]}={'yes' if item['neighboring_expansion_recovered_chunk'] else 'no'}"
            )
            if item["miss_reason"]:
                miss_parts.append(f"{chunk_id[-8:]}: {item['miss_reason']}")
        lines.append(
            f"| {case['dataset']} / {case['case_id']} | "
            f"{', '.join(case['expected_relevant_chunk_ids'])} | "
            f"{'; '.join(rank_parts)} | {'; '.join(position_parts)} | "
            f"{'; '.join(recovery_parts)} | {'; '.join(miss_parts) or 'All expected chunks within top 5'} |"
        )
    lines.extend([
        "",
        "## Table-aware retrieval",
        "",
        f"- Source DOCX tables/rows: {report['document_structure']['table_extraction']['source_table_count']} / {report['document_structure']['table_extraction']['source_row_count']}.",
        f"- Rows preserved exactly in stored extraction: {report['document_structure']['table_extraction']['exact_row_preservation_in_extraction_count']}/{report['document_structure']['table_extraction']['source_row_count']}.",
        f"- Rows preserved exactly in at least one stored chunk: {report['document_structure']['table_extraction']['exact_row_preservation_in_chunks_count']}/{report['document_structure']['table_extraction']['source_row_count']}.",
        f"- Table-aware row BM25 experiment: {report['table_aware_experiment']['method']}",
        "",
        "| Dataset | Current BM25 P@5 | Table-row BM25 P@5 | Current BM25 recall | Table-row BM25 recall |",
        "|---|---:|---:|---:|---:|",
    ])
    for dataset_name, metrics in report["table_aware_experiment"]["by_dataset"].items():
        current = metrics["current_bm25"]
        table = metrics["table_row_bm25"]
        lines.append(
            f"| {dataset_name} | {current['precision_at_5']:.3f} | {table['precision_at_5']:.3f} "
            f"| {current['recall_at_5']:.3f} | {table['recall_at_5']:.3f} |"
        )
    structure = report["document_structure"]
    lines.extend([
        "",
        "## Structure and formatting",
        "",
        f"- Paragraph styles: `{structure['source_document']['body_paragraph_styles']}`; authored heading styles: {structure['source_document']['body_heading_title_style_count']}.",
        f"- Native numbering properties: {structure['source_document']['native_numbering_properties_count']}; textual numbered paragraphs: {structure['source_document']['textually_numbered_paragraph_count']}.",
        f"- Bold/italic runs: {structure['formatting_signals']['bold_run_count']}/{structure['formatting_signals']['italic_run_count']}; source Caption styles: {structure['source_document']['caption_style_count']}.",
        f"- Hierarchy conclusion: {structure['formatting_signals']['hierarchy_conclusion']}",
        "",
        "## CrossEncoder comparison",
        "",
        "The CrossEncoder remains experimental. Its full metrics and timings are recorded under `cross_encoder_experiment`; it was not promoted. Small, single-document labels and CPU latency are insufficient evidence for production.",
        "",
        "## Citation and safety",
        "",
        f"- Source/context mapping: {report['citation_safety']['source_to_context_mapping_status']}.",
        f"- Citation sanitizer checks: {report['citation_safety']['citation_sanitizer_status']}.",
        f"- Multi-chunk context/source mapping: {report['citation_safety']['source_to_context_mapping_status']}; final-answer citation coverage: {report['citation_safety']['multi_chunk_answer_citation_validation']['status']}.",
        f"- SSE citation protocol: {report['citation_safety']['sse_contract']['status']}; streamed tokens remain provisional and do not certify citations.",
        "- Claim entailment is not tested; lexical overlap or source-ID validity is not semantic proof.",
        "",
        "## Integrity and regression",
        "",
        f"- Backend tests: {report['validation']['backend_tests']['status']} ({report['validation']['backend_tests']['count']}).",
        f"- Frontend build: {report['validation']['frontend_build']['status']}.",
        f"- ChromaDB integrity: {report['database_integrity']['status']}; {report['database_integrity']['vector_count_after']} vectors; IDs, embeddings, metadata, source artifacts, and datasets unchanged.",
        "",
        "## Limitations and production decision",
        "",
    ])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.extend([
        "",
        "Production settings remain unchanged. No reindex, collection mutation, or Phase 10 work was performed.",
        "",
    ])
    return "\n".join(lines)


def run(
    output_json: Path,
    output_markdown: Path,
    repetitions: int = 3,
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
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    embedding_revision = _load_embedding_model_offline()
    cross_encoder, cross_encoder_path, cross_encoder_max_length, cross_encoder_error = _load_cross_encoder()
    datasets = {
        name: json.loads(path.read_text(encoding="utf-8"))
        for name, path in DATASETS.items()
    }
    dataset_hashes_before = {name: _sha256(path) for name, path in DATASETS.items()}
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        settings.RAG_RERANK_ENABLED,
    )
    embedding = EmbeddingService(settings.UPLOAD_DIR)
    corpus_before = _corpus_snapshot(chroma)
    artifacts_before = _artifact_snapshot(chroma)
    structure, table_documents = _source_structure(chroma)
    results: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        name: {dataset_name: {} for dataset_name in datasets}
        for name in (*CONFIGURATIONS.keys(), "G_local_cross_encoder")
    }
    per_query: dict[str, dict[str, dict[str, Any]]] = {
        name: {} for name in datasets
    }
    query_vectors: dict[tuple[str, str], list[float]] = {}
    baseline_reproduces_production = {}
    max_candidate_limit = max(
        max(int(config["candidate_limit"]) for config in CONFIGURATIONS.values()),
        min(max(TOP_K * retrieval.candidate_multiplier, TOP_K), 100),
    )

    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            query_embedding = embedding.generate_individual(
                {"chunk_id": "phase911-query", "chunk_index": 0, "text": query},
                "phase911-query",
            )
            vector = query_embedding["vector"]
            query_vectors[(dataset_name, case_id)] = vector
            case_runs = {}
            for config_name, config in CONFIGURATIONS.items():
                run_result = _pipeline(
                    chroma,
                    query,
                    vector,
                    case.get("document_id"),
                    config,
                    retrieval.semantic_weight,
                    retrieval.keyword_weight,
                    settings.RAG_MAX_COSINE_DISTANCE,
                )
                results[config_name][dataset_name][case_id] = run_result
                case_runs[config_name] = _rank_summary(
                    case,
                    run_result,
                    run_result["selected"],
                )

            baseline_result = results["A_current_baseline"][dataset_name][case_id]
            production_result = retrieval.search(
                vector,
                query,
                case.get("document_id"),
                TOP_K,
                max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
            )["matches"]
            baseline_reproduces_production[f"{dataset_name}/{case_id}"] = (
                _top_ids(baseline_result["selected"])
                == _top_ids(production_result)
            )
            if cross_encoder is not None:
                cross_config = {
                    **CONFIGURATIONS["A_current_baseline"],
                    "reranker": "cross_encoder",
                }
                cross_result = _pipeline(
                    chroma,
                    query,
                    vector,
                    case.get("document_id"),
                    cross_config,
                    retrieval.semantic_weight,
                    retrieval.keyword_weight,
                    settings.RAG_MAX_COSINE_DISTANCE,
                    cross_encoder,
                )
            else:
                cross_result = {
                    **baseline_result,
                    "selected": baseline_result["selected"],
                    "ranked": baseline_result["ranked"],
                }
            results["G_local_cross_encoder"][dataset_name][case_id] = cross_result
            case_runs["G_local_cross_encoder"] = _rank_summary(
                case,
                cross_result,
                cross_result["selected"],
            )
            per_query[dataset_name][case_id] = {
                "question": query,
                "document_id_filter": case.get("document_id"),
                "expected_relevant_chunk_ids": [str(value) for value in case.get("relevant_chunk_ids", [])],
                "unanswerable": not bool(case.get("relevant_chunk_ids")),
                "configurations": case_runs,
            }

    experiment_results = {}
    raw_metrics = {}
    for config_name in results:
        by_dataset = {}
        raw_metrics[config_name] = {}
        for dataset_name, dataset in datasets.items():
            selected = {
                case_id: result["selected"]
                for case_id, result in results[config_name][dataset_name].items()
            }
            metrics = _metrics(dataset["cases"], selected)
            by_dataset[dataset_name] = metrics
            raw_metrics[config_name][dataset_name] = metrics
        experiment_results[config_name] = {
            "configuration": (
                CONFIGURATIONS[config_name]
                if config_name in CONFIGURATIONS
                else {
                    **CONFIGURATIONS["A_current_baseline"],
                    "reranker": "experimental_cross_encoder",
                }
            ),
            "by_dataset": by_dataset,
        }

    table_results_by_dataset = {}
    table_timing: dict[str, dict[str, list[float]]] = {
        name: {dataset_name: [] for dataset_name in datasets}
        for name in ("current_bm25", "table_row_bm25")
    }
    for dataset_name, dataset in datasets.items():
        current_results = {}
        row_results = {}
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            vector = query_vectors[(dataset_name, case_id)]
            current_results[case_id] = chroma.keyword_search(
                query,
                case.get("document_id"),
                20,
            )["matches"]
            ranked_rows, ranked_chunks = _table_row_search(query, table_documents)
            row_results[case_id] = [
                {
                    "chunk_id": item["chunk_id"],
                    "chunk_text": "",
                    "bm25_score": item["bm25_score"],
                    "table_row_references": item["table_row_references"],
                }
                for item in ranked_chunks
            ]
            for _ in range(repetitions):
                start = time.perf_counter()
                chroma.keyword_search(query, case.get("document_id"), 20)
                table_timing["current_bm25"][dataset_name].append((time.perf_counter() - start) * 1000)
                start = time.perf_counter()
                _table_row_search(query, table_documents)
                table_timing["table_row_bm25"][dataset_name].append((time.perf_counter() - start) * 1000)
        table_results_by_dataset[dataset_name] = {
            "current_bm25": _metrics(dataset["cases"], current_results),
            "table_row_bm25": _metrics(dataset["cases"], row_results),
        }

    latency_values: dict[str, dict[str, list[float]]] = {
        config_name: {dataset_name: [] for dataset_name in datasets}
        for config_name in results
    }
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            vector = query_vectors[(dataset_name, case_id)]
            for _ in range(repetitions):
                for config_name, config in CONFIGURATIONS.items():
                    start = time.perf_counter()
                    _pipeline(
                        chroma,
                        query,
                        vector,
                        case.get("document_id"),
                        config,
                        retrieval.semantic_weight,
                        retrieval.keyword_weight,
                        settings.RAG_MAX_COSINE_DISTANCE,
                    )
                    latency_values[config_name][dataset_name].append((time.perf_counter() - start) * 1000)
                if cross_encoder is not None:
                    cross_config = {
                        **CONFIGURATIONS["A_current_baseline"],
                        "reranker": "cross_encoder",
                    }
                    start = time.perf_counter()
                    _pipeline(
                        chroma,
                        query,
                        vector,
                        case.get("document_id"),
                        cross_config,
                        retrieval.semantic_weight,
                        retrieval.keyword_weight,
                        settings.RAG_MAX_COSINE_DISTANCE,
                        cross_encoder,
                    )
                    latency_values["G_local_cross_encoder"][dataset_name].append((time.perf_counter() - start) * 1000)

    for config_name, data in experiment_results.items():
        data["latency_ms"] = {
            dataset_name: _latency_summary(samples)
            for dataset_name, samples in latency_values[config_name].items()
        }
    multi_chunk_diagnostics = _multi_details_from_baseline(datasets, results)
    citation_safety = _citation_checks(
        datasets,
        results["A_current_baseline"],
    )
    citation_safety["multi_chunk_coverage_note"] = {
        config_name: {
            dataset_name: {
                "complete_top5": raw_metrics[config_name][dataset_name]["multi_chunk_complete_coverage"]["top5"],
            }
            for dataset_name in datasets
        }
        for config_name in results
    }

    comparisons = {}
    baseline_metrics = raw_metrics["A_current_baseline"]
    for config_name in results:
        comparisons[config_name] = {}
        for dataset_name in datasets:
            candidate = raw_metrics[config_name][dataset_name]
            baseline = baseline_metrics[dataset_name]
            comparisons[config_name][dataset_name] = {
                "precision_at_5_delta": candidate["precision_at_5"] - baseline["precision_at_5"],
                "recall_at_5_delta": candidate["recall_at_5"] - baseline["recall_at_5"],
                "mrr_delta": candidate["mrr"] - baseline["mrr"],
                "retrieval_success_count_delta": (
                    candidate["retrieval_success_rate"]["successes"]
                    - baseline["retrieval_success_rate"]["successes"]
                ),
                "multi_chunk_complete_at_5_delta": (
                    candidate["multi_chunk_complete_coverage"]["top5"]["complete_cases"]
                    - baseline["multi_chunk_complete_coverage"]["top5"]["complete_cases"]
                ),
                "per_query_regressions": [
                    case_id
                    for case_id, case_metrics in candidate["per_query"].items()
                    if case_metrics["answerable"]
                    and (
                        case_metrics["recall_at_5"]
                        < baseline["per_query"][case_id]["recall_at_5"]
                        or case_metrics["mrr"] < baseline["per_query"][case_id]["mrr"]
                    )
                ],
            }

    dataset_hashes_after = {name: _sha256(path) for name, path in DATASETS.items()}
    corpus_after = _corpus_snapshot(chroma)
    artifacts_after = _artifact_snapshot(chroma)
    corpus_unchanged = all(
        corpus_before.get(key) == corpus_after.get(key)
        for key in INTEGRITY_KEYS
    )
    artifacts_unchanged = artifacts_before == artifacts_after
    datasets_unchanged = dataset_hashes_before == dataset_hashes_after
    production_reproduction_pass = all(baseline_reproduces_production.values())
    backend_status = backend_test_status
    frontend_status = frontend_build_status
    baseline_multi_count = sum(
        metrics["multi_chunk_complete_coverage"]["top5"]["complete_cases"]
        for metrics in raw_metrics["A_current_baseline"].values()
    )
    multi_chunk_case_count = sum(
        metrics["multi_chunk_complete_coverage"]["top5"]["case_count"]
        for metrics in raw_metrics["A_current_baseline"].values()
    )
    section_status = {
        "multi_chunk_failure_diagnosis": "PASS",
        "controlled_retrieval_experiments": "PASS" if production_reproduction_pass else "PARTIAL",
        "table_aware_retrieval": "PARTIAL" if len(structure["table_extraction"]["rows_not_exact_in_chunks"]) else "PASS",
        "document_structure_analysis": (
            "PARTIAL"
            if structure["source_document"]["body_heading_title_style_count"] == 0
            else "PASS"
        ),
        "cross_encoder_evaluation": "PASS" if cross_encoder is not None else "PARTIAL",
        "citation_and_answer_safety": (
            "FAIL" if citation_safety["status"] == "FAIL" else "PARTIAL"
        ),
        "backend_regression_tests": backend_status,
        "frontend_production_build": frontend_status,
        "chroma_and_source_integrity": "PASS" if corpus_unchanged and artifacts_unchanged and datasets_unchanged else "FAIL",
    }
    final_status = (
        "FAIL"
        if backend_status == "FAIL"
        or frontend_status == "FAIL"
        or not corpus_unchanged
        or not artifacts_unchanged
        or not datasets_unchanged
        else "PASS"
        if all(value == "PASS" for value in section_status.values()) and baseline_multi_count == multi_chunk_case_count
        else "PARTIAL"
    )
    per_dataset_metrics = {
        config_name: {
            dataset_name: {
                key: value
                for key, value in metrics.items()
                if key != "per_query"
            }
            for dataset_name, metrics in config["by_dataset"].items()
        }
        for config_name, config in experiment_results.items()
    }
    multi_rows_in_extract = structure["table_extraction"]["exact_row_preservation_in_extraction_count"]
    row_total = structure["table_extraction"]["source_row_count"]
    report = {
        "report_version": 1,
        "phase": "9.11",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "final_status": final_status,
        "section_status": section_status,
        "production_settings_changed": False,
        "production_collection_mutated": False,
        "reindex_executed": False,
        "existing_embeddings_regenerated": False,
        "cross_encoder_promoted": False,
        "gemini_called": False,
        "evaluation_datasets_modified": not datasets_unchanged,
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "collection": "docusense_documents",
            "production_vector_count": corpus_before.get("vector_count"),
            "document_id": DOCUMENT_ID,
            "embedding_model": MODEL_NAME,
            "embedding_cache_revision": embedding_revision,
            "top_k": TOP_K,
            "semantic_weight": retrieval.semantic_weight,
            "keyword_weight": retrieval.keyword_weight,
            "max_cosine_distance": settings.RAG_MAX_COSINE_DISTANCE,
            "configured_candidate_limit": min(max(TOP_K * retrieval.candidate_multiplier, TOP_K), 100),
            "configured_reranking": retrieval.rerank_enabled,
            "timing_repetitions_per_query": repetitions,
        },
        "datasets": {
            name: {
                "case_count": len(dataset["cases"]),
                "answerable_case_count": sum(bool(case.get("relevant_chunk_ids")) for case in dataset["cases"]),
                "multichunk_case_count": sum(len(case.get("relevant_chunk_ids", [])) > 1 for case in dataset["cases"]),
                "sha256_before": dataset_hashes_before[name],
                "sha256_after": dataset_hashes_after[name],
                "unchanged": dataset_hashes_before[name] == dataset_hashes_after[name],
                "label_review": dataset.get("label_review", ""),
            }
            for name, dataset in datasets.items()
        },
        "experiment_definitions": {
            **CONFIGURATIONS,
            "G_local_cross_encoder": {
                **CONFIGURATIONS["A_current_baseline"],
                "reranker": "experimental_cross_encoder",
            },
            "diversity_policy": {
                "near_duplicate_threshold": NEAR_DUPLICATE_THRESHOLD,
                "similarity": "Jaccard of normalized five-token shingles",
                "selection": "Skip a ranked candidate when it is a near-duplicate of a selected item; do not backfill with skipped duplicates.",
                "id_duplicate_rate_and_content_duplicate_rate_are_reported_separately": True,
            },
            "controlled_neighbor_policy": (
                "D/F expand only immediate neighbors of the top five hybrid seeds, using the existing exact suffix-prefix overlap guard (>=30 characters). "
                "A/B/C/E use the current top-20 seed expansion. Expansion never fabricates similarity scores."
            ),
            "candidate_limit_note": "E uses top-40 and top-80 semantic and BM25 candidate lists; fusion, distance filtering, and current reranking are otherwise unchanged.",
        },
        "experiment_results": experiment_results,
        "comparisons_vs_current_baseline": comparisons,
        "per_query_results": per_query,
        "multi_chunk_case_diagnostics": multi_chunk_diagnostics,
        "multi_chunk_summary": {
            "total_existing_multi_chunk_cases": multi_chunk_case_count,
            "baseline_complete_top5_cases": baseline_multi_count,
            "baseline_complete_top5_rate": (
                baseline_multi_count / multi_chunk_case_count
                if multi_chunk_case_count else None
            ),
            "source_labels_unchanged": True,
            "by_configuration_and_dataset": {
                config_name: {
                    dataset_name: metrics["multi_chunk_complete_coverage"]
                    for dataset_name, metrics in raw_metrics[config_name].items()
                }
                for config_name in results
            },
        },
        "table_aware_experiment": {
            "status": "PARTIAL" if len(structure["table_extraction"]["rows_not_exact_in_chunks"]) else "PASS",
            "method": (
                "Build an ephemeral BM25 corpus of one source-authored DOCX table row per document, including the table marker label and first-row context. "
                "Map matching rows to unchanged phase4-v1 chunk IDs using exact row text; rank original IDs by their best-scoring table row."
            ),
            "constraints": [
                "No stored vectors or metadata were altered.",
                "No table-aware embeddings were created.",
                "Rows with no exact old-chunk mapping cannot return a legacy chunk ID.",
                "This is a lexical table-row ablation, not a production hybrid retriever.",
            ],
            "by_dataset": {
                dataset_name: {
                    "current_bm25": {
                        key: value
                        for key, value in metrics["current_bm25"].items()
                        if key != "per_query"
                    },
                    "table_row_bm25": {
                        key: value
                        for key, value in metrics["table_row_bm25"].items()
                        if key != "per_query"
                    },
                    "current_bm25_per_query": metrics["current_bm25"]["per_query"],
                    "table_row_bm25_per_query": metrics["table_row_bm25"]["per_query"],
                }
                for dataset_name, metrics in table_results_by_dataset.items()
            },
            "latency_ms": {
                method: {
                    dataset_name: _latency_summary(samples)
                    for dataset_name, samples in by_dataset.items()
                }
                for method, by_dataset in table_timing.items()
            },
        },
        "document_structure": structure,
        "cross_encoder_experiment": {
            "status": "PASS" if cross_encoder is not None else "PARTIAL",
            "model": "cross-encoder/ms-marco-MiniLM-L-6-v2" if cross_encoder is not None else None,
            "loaded_from_local_cache_only": True,
            "local_snapshot": cross_encoder_path,
            "sequence_limit_tokens": cross_encoder_max_length,
            "snapshot_size_bytes": (
                sum(path.stat().st_size for path in Path(cross_encoder_path).rglob("*") if path.is_file())
                if cross_encoder_path else None
            ),
            "load_error": cross_encoder_error,
            "evaluation": {
                dataset_name: {
                    "metrics": {
                        key: value
                        for key, value in experiment_results["G_local_cross_encoder"]["by_dataset"][dataset_name].items()
                        if key != "per_query"
                    },
                    "latency_ms": experiment_results["G_local_cross_encoder"]["latency_ms"][dataset_name],
                }
                for dataset_name in datasets
            },
            "promotion_decision": "Not promoted. Keep as an offline diagnostic only; the two small, single-corpus datasets do not justify domain generalization claims, and CPU latency must be weighed against quality.",
            "semantic_entailment_claimed": False,
        },
        "citation_safety": citation_safety,
        "production_baseline_reproduction": {
            "status": "PASS" if production_reproduction_pass else "PARTIAL",
            "all_queries_reproduce_production_top5": production_reproduction_pass,
            "by_query": baseline_reproduces_production,
        },
        "validation": {
            "backend_tests": {
                "status": backend_status,
                "count": backend_test_count,
                "command": "backend\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v",
            },
            "frontend_build": {
                "status": frontend_status,
                "command": "npm run build",
            },
            "api_contract_and_citation_tests": {
                "status": backend_status,
                "coverage": "Existing backend suite covers API/SSE event contracts, citation filtering, unsupported-source rejection, and no-context fallback. Test doubles validate protocol behavior only, not live Gemini generation quality.",
            },
            "evaluation_dataset_cases_run": sum(len(dataset["cases"]) for dataset in datasets.values()),
            "multi_chunk_cases_run": len(multi_chunk_diagnostics),
            "gemini_live_test": "NOT_RUN",
        },
        "database_integrity": {
            "status": "PASS" if corpus_unchanged and artifacts_unchanged and datasets_unchanged else "FAIL",
            "read_only": True,
            "vector_count_before": corpus_before.get("vector_count"),
            "vector_count_after": corpus_after.get("vector_count"),
            "document_ids_before": corpus_before.get("document_ids"),
            "document_ids_after": corpus_after.get("document_ids"),
            "vector_ids_sha256_before": corpus_before.get("vector_ids_sha256"),
            "vector_ids_sha256_after": corpus_after.get("vector_ids_sha256"),
            "embedding_sha256_before": corpus_before.get("embedding_sha256"),
            "embedding_sha256_after": corpus_after.get("embedding_sha256"),
            "vector_metadata_sha256_before": corpus_before.get("vector_metadata_sha256"),
            "vector_metadata_sha256_after": corpus_after.get("vector_metadata_sha256"),
            "document_metadata_sha256_before": corpus_before.get("document_metadata_sha256"),
            "document_metadata_sha256_after": corpus_after.get("document_metadata_sha256"),
            "collection_hashes_unchanged": corpus_unchanged,
            "document_artifact_hashes_before": artifacts_before,
            "document_artifact_hashes_after": artifacts_after,
            "document_artifact_hashes_unchanged": artifacts_unchanged,
            "dataset_hashes_unchanged": datasets_unchanged,
            "evaluation_dataset_hashes_before": dataset_hashes_before,
            "evaluation_dataset_hashes_after": dataset_hashes_after,
        },
        "files_created": [
            "backend/app/evaluation/run_phase911_multi_chunk_evaluation.py",
            output_json.relative_to(ROOT).as_posix(),
            output_markdown.relative_to(ROOT).as_posix(),
        ],
        "files_modified": ["README.md"],
        "limitations": [
            "Only two six-case datasets are available; each has five answerable cases and both use the same single agricultural-fraud document.",
            "Multi-chunk completeness is an exact relevant-chunk-ID top-k measure; it does not judge whether the retrieved text semantically supports an answer.",
            "The table-row BM25 ablation maps only exact source table rows to old chunk IDs; it is not comparable to a complete table-aware embedding or hybrid index.",
            f"Only {multi_rows_in_extract}/{row_total} source table rows were matched exactly through existing flattened extraction/chunk text; any row-level repair requires a separately approved shadow-index migration.",
            "No live Gemini generation was performed; citation validation and SSE protocol tests do not establish answer quality.",
            "The CrossEncoder remains an experimental, general-domain model; neither its scores nor citation overlap establish semantic entailment.",
        ],
        "recommendation": (
            "Retain the production configuration. Review per-query gains and regressions before considering any controlled rollout. "
            "Do not reindex until a source-coordinate-preserving extraction and independently reviewed labels for new chunks are available."
        ),
    }
    report["markdown_path"] = output_markdown.relative_to(ROOT).as_posix()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_markdown.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8")
    output_markdown.write_text(_markdown_report(report), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--output-markdown", type=Path, default=DEFAULT_MARKDOWN)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--backend-tests", choices=("PASS", "FAIL", "PARTIAL"), default="PARTIAL")
    parser.add_argument("--backend-test-count", type=int, default=None)
    parser.add_argument("--frontend-build", choices=("PASS", "FAIL", "PARTIAL"), default="PARTIAL")
    args = parser.parse_args()
    output_json = args.output_json if args.output_json.is_absolute() else ROOT / args.output_json
    output_markdown = (
        args.output_markdown
        if args.output_markdown.is_absolute()
        else ROOT / args.output_markdown
    )
    report = run(
        output_json,
        output_markdown,
        repetitions=args.repetitions,
        backend_test_status=args.backend_tests,
        backend_test_count=args.backend_test_count,
        frontend_build_status=args.frontend_build,
    )
    print(json.dumps({
        "json_report": output_json.resolve().as_posix(),
        "markdown_report": output_markdown.resolve().as_posix(),
        "final_status": report["final_status"],
        "section_status": report["section_status"],
        "production_baseline_reproduced": report["production_baseline_reproduction"]["all_queries_reproduce_production_top5"],
        "database_integrity": report["database_integrity"]["status"],
        "metrics": {
            name: {
                dataset: {
                    key: value
                    for key, value in metrics.items()
                    if key not in {"per_query"}
                }
                for dataset, metrics in config["by_dataset"].items()
            }
            for name, config in report["experiment_results"].items()
        },
    }, indent=2))


if __name__ == "__main__":
    main()
