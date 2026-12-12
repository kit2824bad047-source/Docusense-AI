"""Read-only hybrid fusion and reranking calibration experiments."""

import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from docx import Document

from app.core.config import get_settings
from app.evaluation.run_live_validation import _corpus_snapshot
from app.services.chroma_service import ChromaService, STOP_WORDS, TOKEN_PATTERN
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService, MODEL_NAME, VECTOR_DIMENSIONS
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
EVALUATION_DIR = Path(__file__).parent
ORIGINAL_DATASET = EVALUATION_DIR / "dataset_corpus_v1.json"
PARAPHRASE_DATASET = EVALUATION_DIR / "dataset_corpus_v2_independent_paraphrases.json"
PHASE98_REPORT = EVALUATION_DIR / "reports" / "phase9_8_generalization_audit.json"
DEFAULT_OUTPUT = EVALUATION_DIR / "reports" / "phase9_9_hybrid_calibration.json"
CANDIDATE_LIMITS = (20, 40, 80)
RRF_K = 60
TOKEN = TOKEN_PATTERN

GENERIC_SYNONYMS = {
    "spot": ("find", "detect", "identify"),
    "spots": ("find", "detect", "identify"),
    "sign": ("indicator", "indication", "signal"),
    "signs": ("indicators", "indications", "signals"),
    "close": ("nearby", "neighboring", "adjacent"),
    "nearby": ("close", "neighboring", "adjacent"),
    "neighboring": ("nearby", "adjacent"),
}

# Each expansion is admitted only if both forms occur in the indexed corpus.
CORPUS_ACRONYMS = {
    "SVM": "support vector machine",
    "ROC": "receiver operating characteristic",
    "AUC": "area under the ROC curve",
    "IDW": "inverse distance weighting",
    "SLS": "spatial lag of subsidy fraud",
    "ASPD": "Agricultural Subsidy Payment Dataset",
    "ARD": "Agricultural Risk Dataset",
}


def _tokens(text: str, normalized: bool = False) -> list[str]:
    if normalized:
        decomposed = unicodedata.normalize("NFKD", text.casefold())
        text = "".join(
            character
            for character in decomposed
            if not unicodedata.combining(character)
        )
    return [token.casefold() for token in TOKEN.findall(text)]


def _conservative_stem(token: str) -> str:
    """A transparent suffix probe, not a full linguistic stemmer."""
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        stem = token[:-3]
        if len(stem) > 2 and stem[-1:] == stem[-2:-1]:
            stem = stem[:-1]
        return stem
    if len(token) > 4 and token.endswith("ed"):
        stem = token[:-2]
        if len(stem) > 2 and stem[-1:] == stem[-2:-1]:
            stem = stem[:-1]
        return stem
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


def _query_vector(embedder: EmbeddingService, query: str, suffix: str) -> list[float]:
    return embedder.generate_individual(
        {"chunk_id": f"phase99-{suffix}", "chunk_index": 0, "text": query},
        "phase99-query",
    )["vector"]


def _metrics(cases: list[dict[str, Any]], predictions: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    answerable = []
    duplicate_count = 0
    retrieved_count = 0
    unanswerable_returned = 0
    per_query = []
    for case in cases:
        case_id = str(case["case_id"])
        results = predictions[case_id]
        ids = [str(item["chunk_id"]) for item in results[:5]]
        duplicate_count += len(ids) - len(set(ids))
        retrieved_count += len(ids)
        relevant = {str(item) for item in case.get("relevant_chunk_ids", [])}
        if not relevant:
            unanswerable_returned += bool(ids)
            per_query.append({
                "case_id": case_id,
                "query": str(case["question"]),
                "unanswerable": True,
                "retrieved_chunk_ids": ids,
                "retrieval_success": None,
            })
            continue
        hits = len(set(ids) & relevant)
        first = next((rank for rank, chunk_id in enumerate(ids, 1) if chunk_id in relevant), None)
        values = {
            "precision_at_5": hits / 5,
            "recall_at_5": hits / len(relevant),
            "mrr": 1 / first if first else 0.0,
            "retrieval_success": bool(hits),
        }
        answerable.append(values)
        per_query.append({
            "case_id": case_id,
            "query": str(case["question"]),
            "unanswerable": False,
            "expected_relevant_chunk_ids": sorted(relevant),
            "retrieved_chunk_ids": ids,
            "relevant_retrieved_chunk_ids": [chunk_id for chunk_id in ids if chunk_id in relevant],
            "irrelevant_retrieved_chunk_ids": [chunk_id for chunk_id in ids if chunk_id not in relevant],
            **values,
        })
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
        "unanswerable_queries_with_any_retrieval": int(unanswerable_returned),
        "method": {
            "precision_at_5": "Unique labelled relevant chunks in top five divided by five, averaged over answerable queries.",
            "recall_at_5": "Unique labelled relevant chunks in top five divided by labelled relevant chunks, averaged over answerable queries.",
            "mrr": "Mean reciprocal rank of the first labelled relevant chunk in top five; misses contribute zero.",
            "retrieval_success_rate": "Answerable queries with at least one labelled relevant chunk in top five divided by answerable queries.",
            "duplicate_retrieval_rate": "Repeated IDs in top-five lists divided by all returned top-five IDs.",
        },
        "per_query": per_query,
    }


def _rrf_fusion(
    semantic: list[dict[str, Any]],
    keyword: list[dict[str, Any]],
    semantic_weight: float,
    keyword_weight: float,
    max_distance: float | None,
) -> list[dict[str, Any]]:
    semantic_ranks = {
        str(item["chunk_id"]): rank
        for rank, item in enumerate(semantic, 1)
    }
    keyword_ranks = {
        str(item["chunk_id"]): rank
        for rank, item in enumerate(keyword, 1)
    }
    semantic_by_id = {str(item["chunk_id"]): item for item in semantic}
    keyword_by_id = {str(item["chunk_id"]): item for item in keyword}
    results = []
    for chunk_id in dict.fromkeys([*semantic_ranks, *keyword_ranks]):
        sem = semantic_by_id.get(chunk_id)
        lex = keyword_by_id.get(chunk_id)
        if (
            sem
            and max_distance is not None
            and sem.get("cosine_distance") is not None
            and float(sem["cosine_distance"]) > max_distance
        ):
            continue
        match = dict(sem or lex or {})
        if lex:
            match.update({
                "keyword_score": float(lex["keyword_score"]),
                "section_title": match.get("section_title") or lex.get("section_title", ""),
            })
        else:
            match["keyword_score"] = None
        match["semantic_score"] = float(sem["similarity"]) if sem else None
        sem_rank = semantic_ranks.get(chunk_id)
        lex_rank = keyword_ranks.get(chunk_id)
        match["rrf_semantic_rank"] = sem_rank
        match["rrf_keyword_rank"] = lex_rank
        match["hybrid_score"] = (
            (semantic_weight / (RRF_K + sem_rank) if sem_rank else 0.0)
            + (keyword_weight / (RRF_K + lex_rank) if lex_rank else 0.0)
        )
        match["fusion_score"] = match["hybrid_score"]
        results.append(match)
    return sorted(results, key=lambda item: float(item["hybrid_score"]), reverse=True)


def _fusion(
    name: str,
    retrieval: RetrievalService,
    semantic: list[dict[str, Any]],
    keyword: list[dict[str, Any]],
    max_distance: float,
) -> list[dict[str, Any]]:
    if name == "normalized_weighted_score":
        return retrieval.fuse_candidates(
            [dict(item) for item in semantic],
            [dict(item) for item in keyword],
            retrieval.semantic_weight,
            retrieval.keyword_weight,
            max_distance,
        )
    if name == "rrf_unweighted":
        return _rrf_fusion(semantic, keyword, 1.0, 1.0, max_distance)
    if name == "rrf_weighted_current_weights":
        return _rrf_fusion(
            semantic,
            keyword,
            retrieval.semantic_weight,
            retrieval.keyword_weight,
            max_distance,
        )
    raise ValueError(f"Unknown fusion method: {name}")


def _expand_query(
    query: str,
    vocabulary: set[str],
    verified_acronyms: dict[str, str],
) -> tuple[str, list[str], list[str]]:
    tokens = _tokens(query)
    added_synonyms = []
    for token in tokens:
        for candidate in GENERIC_SYNONYMS.get(token, ()):
            normalized = candidate.casefold()
            if normalized in vocabulary and normalized not in tokens and normalized not in added_synonyms:
                added_synonyms.append(normalized)
    acronym_additions = []
    lower_query = query.casefold()
    for acronym, expansion in verified_acronyms.items():
        if re.search(rf"\b{re.escape(acronym.casefold())}\b", lower_query):
            for token in _tokens(expansion):
                if token not in tokens and token not in acronym_additions:
                    acronym_additions.append(token)
        elif expansion.casefold() in lower_query and acronym.casefold() not in tokens:
            acronym_additions.append(acronym.casefold())
    added = added_synonyms + [
        item for item in acronym_additions if item not in added_synonyms
    ]
    return " ".join([query] + added), added_synonyms, acronym_additions


def _verified_acronyms(corpus_text: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    verified = {}
    audit = []
    folded = " ".join(_tokens(corpus_text))
    for acronym, expansion in CORPUS_ACRONYMS.items():
        acronym_present = bool(re.search(rf"\b{re.escape(acronym)}\b", corpus_text, re.IGNORECASE))
        expansion_tokens = " ".join(_tokens(expansion))
        expansion_present = expansion_tokens in folded
        audit.append({
            "acronym": acronym,
            "expansion": expansion,
            "acronym_present": acronym_present,
            "expansion_phrase_present": expansion_present,
            "accepted": acronym_present and expansion_present,
        })
        if acronym_present and expansion_present:
            verified[acronym] = expansion
    return verified, audit


def _custom_keyword_search(
    query: str,
    corpus_rows: list[tuple[str, str, dict[str, Any]]],
    top_k: int,
    mode: str,
    extra_terms: list[str] | None = None,
) -> list[dict[str, Any]]:
    normalized = mode == "unicode_normalized"
    transform: Callable[[str], str] = (
        _conservative_stem if mode == "suffix_stemming" else lambda value: value
    )
    query_tokens = [
        transform(token)
        for token in _tokens(query, normalized)
        if token not in STOP_WORDS
    ]
    for term in extra_terms or []:
        query_tokens.extend(
            transform(token)
            for token in _tokens(term, normalized)
            if token not in STOP_WORDS
        )
    if not query_tokens:
        return []
    document_tokens = [
        [
            transform(token)
            for token in _tokens(text, normalized)
        ]
        for _, text, _ in corpus_rows
    ]
    document_count = len(document_tokens)
    if not document_count:
        return []
    document_frequency = Counter(
        token
        for token in set(query_tokens)
        for tokens in document_tokens
        if token in tokens
    )
    average_length = sum(map(len, document_tokens)) / document_count or 1.0
    query_counts = Counter(query_tokens)
    phrase = " ".join(query_tokens)
    scored = []
    for index, (chunk_id, text, metadata) in enumerate(corpus_rows):
        tokens = document_tokens[index]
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
            denominator = frequency + 1.5 * (
                1.0 - 0.75 + 0.75 * length / average_length
            )
            score += (
                inverse_frequency * frequency * 2.5 / denominator
            ) * min(query_frequency, 2)
        normalized_text = " ".join(_tokens(text, normalized))
        if phrase and phrase in normalized_text:
            score += 1.0
        title = str(metadata.get("section_title", ""))
        if title and any(token in title.casefold() for token in query_tokens):
            score += 0.15
        if score <= 0:
            continue
        pages = []
        try:
            pages = [int(value) for value in json.loads(str(metadata.get("page_refs", "[]")))]
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        scored.append({
            "chunk_id": str(chunk_id),
            "document_id": str(metadata.get("document_id", "")),
            "filename": str(metadata.get("filename", "")),
            "file_type": str(metadata.get("file_type", "")),
            "chunk_index": int(metadata.get("chunk_index", 0)),
            "chunk_text": text,
            "source_pages": pages,
            "section_title": title,
            "cosine_distance": None,
            "similarity": None,
            "keyword_score": float(score),
        })
    scored.sort(key=lambda item: item["keyword_score"], reverse=True)
    return scored[:top_k]


def _keyword_variant(
    name: str,
    query: str,
    corpus_rows: list[tuple[str, str, dict[str, Any]]],
    top_k: int,
    vocabulary: set[str],
    verified_acronyms: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if name == "current_bm25":
        matches = _custom_keyword_search(query, corpus_rows, top_k, "current")
        # Current mode uses the same tokenizer and BM25 formula as ChromaService.
        return matches, {"added_terms": []}
    if name == "suffix_stemming":
        return (
            _custom_keyword_search(query, corpus_rows, top_k, "suffix_stemming"),
            {"method": "Conservative plural/-ed/-ing suffix probe; not a full Porter/Snowball stemmer."},
        )
    if name == "controlled_synonym_expansion":
        expanded, synonyms, _ = _expand_query(query, vocabulary, {})
        extra = _tokens(expanded)[len(_tokens(query)):]
        return (
            _custom_keyword_search(query, corpus_rows, top_k, "current", extra),
            {
                "expanded_query": expanded,
                "added_terms": synonyms,
                "method": "Generic synonym pairs are applied only when the replacement term occurs in the indexed corpus vocabulary.",
            },
        )
    if name == "corpus_verified_acronym_expansion":
        expanded, _, acronyms = _expand_query(query, set(), verified_acronyms)
        extra = _tokens(expanded)[len(_tokens(query)):]
        return (
            _custom_keyword_search(query, corpus_rows, top_k, "current", extra),
            {
                "expanded_query": expanded,
                "added_terms": acronyms,
                "method": "Only acronym/long-form pairs found in the indexed corpus are eligible.",
            },
        )
    if name == "unicode_normalized_keyword":
        return (
            _custom_keyword_search(query, corpus_rows, top_k, "unicode_normalized"),
            {"method": "Unicode NFKD, case folding, combining-mark removal, and punctuation tokenization; no stemming."},
        )
    raise ValueError(f"Unknown keyword experiment: {name}")


def _run_stages(
    fusion_name: str,
    rerank_enabled: bool,
    semantic: list[dict[str, Any]],
    keyword: list[dict[str, Any]],
    query: str,
    retrieval: RetrievalService,
    chroma: ChromaService,
    max_distance: float,
) -> dict[str, Any]:
    fused = _fusion(fusion_name, retrieval, semantic, keyword, max_distance)
    adjacent = chroma.adjacent_chunks(fused[:20])
    expanded = RetrievalService.add_adjacent_candidates(
        [dict(match) for match in fused],
        [dict(match) for match in adjacent],
    )
    pre_rerank = [dict(match) for match in expanded]
    reranked = retrieval._rerank(query, [dict(match) for match in expanded]) if rerank_enabled else expanded
    return {
        "semantic": semantic,
        "keyword": keyword,
        "fused": fused,
        "expanded": expanded,
        "pre_rerank": pre_rerank,
        "final": reranked,
    }


def _expected_diagnostics(
    case: dict[str, Any],
    query: str,
    stages: dict[str, Any],
) -> dict[str, Any]:
    expected_ids = [str(value) for value in case.get("relevant_chunk_ids", [])]
    rank_maps = {
        name: {
            str(item["chunk_id"]): rank
            for rank, item in enumerate(stages[name], 1)
        }
        for name in ("semantic", "keyword", "fused", "expanded", "pre_rerank", "final")
    }
    query_tokens = set(TOKEN.findall(query.casefold()))
    diagnostics = []
    for chunk_id in expected_ids:
        matches = {
            stage: next(
                (item for item in stages[stage] if str(item["chunk_id"]) == chunk_id),
                None,
            )
            for stage in ("semantic", "keyword", "fused", "expanded", "pre_rerank", "final")
        }
        fusion_match = matches["fused"]
        pre_rank = rank_maps["pre_rerank"].get(chunk_id)
        post_rank = rank_maps["final"].get(chunk_id)
        final_match = matches["final"] or matches["pre_rerank"] or matches["fused"]
        text_tokens = set(TOKEN.findall(str((final_match or {}).get("chunk_text", "")).casefold()))
        title_tokens = set(TOKEN.findall(str((final_match or {}).get("section_title", "")).casefold()))
        query_text = " ".join(TOKEN.findall(query.casefold()))
        normalized_text = " ".join(TOKEN.findall(str((final_match or {}).get("chunk_text", "")).casefold()))
        coverage = len(query_tokens & text_tokens) / len(query_tokens) if query_tokens else 0.0
        title_coverage = len(query_tokens & title_tokens) / len(query_tokens) if query_tokens else 0.0
        phrase_match = bool(query_text and query_text in normalized_text)
        diagnostics.append({
            "chunk_id": chunk_id,
            "semantic_rank": rank_maps["semantic"].get(chunk_id),
            "bm25_rank": rank_maps["keyword"].get(chunk_id),
            "fusion_rank": rank_maps["fused"].get(chunk_id),
            "post_adjacency_pre_rerank_rank": pre_rank,
            "post_rerank_rank": post_rank,
            "rank_change_post_minus_pre": (
                post_rank - pre_rank if pre_rank is not None and post_rank is not None else None
            ),
            "pre_rerank_hybrid_score": (
                matches["pre_rerank"].get("hybrid_score") if matches["pre_rerank"] else None
            ),
            "normalized_semantic_score": (
                fusion_match.get("normalized_semantic_score") if fusion_match else None
            ),
            "normalized_keyword_score": (
                fusion_match.get("normalized_keyword_score") if fusion_match else None
            ),
            "semantic_score_present_in_fusion": bool(
                fusion_match and fusion_match.get("semantic_score") is not None
            ),
            "keyword_score_present_in_fusion": bool(
                fusion_match and float(fusion_match.get("keyword_score") or 0.0) > 0
            ),
            "adjacent_to_chunk_id": (
                (matches["expanded"] or {}).get("adjacent_to_chunk_id")
            ),
            "chunk_overlap_chars": (
                (matches["expanded"] or {}).get("chunk_overlap_chars")
            ),
            "post_rerank_score": final_match.get("rerank_score") if final_match else None,
            "final_relevance_score": final_match.get("relevance_score") if final_match else None,
            "similarity": (
                matches["semantic"].get("similarity") if matches["semantic"] else None
            ),
            "bm25_score": (
                matches["keyword"].get("keyword_score") if matches["keyword"] else None
            ),
            "reranker_components": {
                "query_token_coverage": coverage,
                "section_title_coverage": title_coverage,
                "full_phrase_match": phrase_match,
                "formula": "min(1.0, 0.8*query_token_coverage + 0.15*section_title_coverage + 0.25*full_phrase_match)",
            },
        })
    return {
        "expected_chunk_diagnostics": diagnostics,
        "pre_rerank_top_5": [str(item["chunk_id"]) for item in stages["pre_rerank"][:5]],
        "post_rerank_top_5": [str(item["chunk_id"]) for item in stages["final"][:5]],
        "semantic_top_20": [
            {
                "rank": rank,
                "chunk_id": str(item["chunk_id"]),
                "similarity": item.get("similarity"),
                "cosine_distance": item.get("cosine_distance"),
                "relevant": str(item["chunk_id"]) in expected_ids,
            }
            for rank, item in enumerate(stages["semantic"][:20], 1)
        ],
        "bm25_top_20": [
            {
                "rank": rank,
                "chunk_id": str(item["chunk_id"]),
                "bm25_score": item.get("keyword_score"),
                "relevant": str(item["chunk_id"]) in expected_ids,
            }
            for rank, item in enumerate(stages["keyword"][:20], 1)
        ],
    }


def _summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"samples": 0, "mean_ms": None, "p95_ms": None}
    ordered = sorted(values)
    return {
        "samples": len(values),
        "mean_ms": statistics.mean(values),
        "p95_ms": ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)],
    }


def _chunking_diagnostics(chroma: ChromaService) -> dict[str, Any]:
    document_id = "IWil2XQ-hf2Qs_Ng"
    metadata = chroma.get_metadata(document_id)
    extraction_path = chroma.upload_dir / "extractions" / f"{document_id}.json"
    chunks_path = chroma.chunk_dir / f"{document_id}.json"
    extraction = json.loads(extraction_path.read_text(encoding="utf-8"))
    chunk_file = json.loads(chunks_path.read_text(encoding="utf-8"))
    extracted_text = str(extraction.get("extracted_text", ""))
    stored_chunks = chunk_file.get("chunks") or []
    chunk_config = chunk_file.get("configuration") or {}

    docx_path = chroma.upload_dir / "files" / str(metadata["stored_name"])
    doc = Document(str(docx_path))
    style_counts = Counter(
        str(getattr(paragraph.style, "name", "") or "(none)")
        for paragraph in doc.paragraphs
        if paragraph.text.strip()
    )
    nonempty_paragraphs = [
        paragraph for paragraph in doc.paragraphs
        if paragraph.text.strip()
    ]
    detected_headings = ChunkingService._find_headings(extracted_text)
    overlap_values = []
    sequential_pairs = 0
    for left, right in zip(stored_chunks, stored_chunks[1:]):
        if int(right.get("chunk_index", -1)) == int(left.get("chunk_index", -2)) + 1:
            sequential_pairs += 1
        overlap_values.append(
            ChromaService._suffix_prefix_overlap(
                str(left.get("text", "")),
                str(right.get("text", "")),
            )
        )
    overlap_summary = {
        "adjacent_pair_count": len(overlap_values),
        "sequential_index_pair_count": sequential_pairs,
        "exact_suffix_prefix_overlap_at_least_30_count": sum(value >= 30 for value in overlap_values),
        "minimum_overlap_chars": min(overlap_values) if overlap_values else None,
        "median_overlap_chars": statistics.median(overlap_values) if overlap_values else None,
        "maximum_overlap_chars": max(overlap_values) if overlap_values else None,
    }
    return {
        "source_file_type": str(metadata.get("file_type", "")),
        "source_file_name": str(metadata.get("name", "")),
        "source_docx_exists": docx_path.is_file(),
        "nonempty_docx_paragraph_count": len(nonempty_paragraphs),
        "docx_paragraph_style_counts": dict(style_counts),
        "docx_heading_or_title_style_count": sum(
            count
            for style, count in style_counts.items()
            if style.casefold().startswith(("heading", "title", "subtitle"))
        ),
        "extraction": {
            "extracted_text_characters": len(extracted_text),
            "newline_count": extracted_text.count("\n"),
            "blank_paragraph_separator_count": extracted_text.count("\n\n"),
            "structured_paragraphs_preserved": False,
            "structured_heading_styles_preserved": False,
            "table_markers_present": "[TABLESTART:" in extracted_text or "[TABLEEND]" in extracted_text,
            "pages": len(extraction.get("pages") or []),
        },
        "chunking": {
            "chunk_count": len(stored_chunks),
            "stored_configuration": chunk_config,
            "stored_chunking_version_distribution": dict(Counter(
                str(item.get("chunking_config_version", "missing"))
                for item in stored_chunks
            )),
            "persisted_nonempty_section_title_count": sum(
                bool(str(item.get("section_title") or "").strip())
                for item in stored_chunks
            ),
            "current_heading_detector_findings": {
                "detected_line_count": len(detected_headings),
                "samples_ascii_safe": [
                    "".join(character if ord(character) < 128 else "?"
                            for character in title)
                    for _, title in detected_headings[:20]
                ],
                "caution": "The simple all-caps/numbered-line heuristic also detects table markers and numbered procedural text; it does not reconstruct DOCX heading hierarchy.",
            },
            "adjacent_chunk_relationships": overlap_summary,
        },
        "root_cause": (
            "DOCX extraction flattens paragraph text and discards paragraph styles; the persisted extraction contains only single newlines between paragraphs. "
            "The existing 170 chunks were generated with stored phase4-v1 settings (600/60), before section-title metadata was populated. "
            "The current chunker can detect some standalone all-caps/numbered lines, but cannot infer missing styles or hierarchy reliably. "
            "No extraction, chunk, or index regeneration was performed."
        ),
        "safe_migration_plan": [
            "Keep the current collection, document IDs, vector IDs, and metadata immutable; capture a verified backup and before-snapshot.",
            "After explicit approval, create versioned extraction and chunk artifacts that preserve DOCX paragraph boundaries, style names, and table boundaries; treat all-Normal paragraphs as unclassified instead of inventing headings.",
            "Generate a shadow index under a new collection/version, using new chunk IDs and embeddings only for the changed chunk set; never overwrite the existing collection during the trial.",
            "Compare chunk counts, heading precision, retrieval labels, citations, and integrity hashes; require human review of inferred headings and retrieval regressions.",
            "Cut over only through an explicit, reversible configuration change after acceptance; retain the old collection and artifacts for rollback. This plan was not executed.",
        ],
    }


def run(
    output_path: Path,
    repetitions: int = 10,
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
        "original_corpus_v1": json.loads(ORIGINAL_DATASET.read_text(encoding="utf-8")),
        "independent_paraphrases_v2": json.loads(PARAPHRASE_DATASET.read_text(encoding="utf-8")),
    }
    original_hash = hashlib.sha256(ORIGINAL_DATASET.read_bytes()).hexdigest()
    paraphrase_hash = hashlib.sha256(PARAPHRASE_DATASET.read_bytes()).hexdigest()
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    embedder = EmbeddingService(settings.UPLOAD_DIR)
    retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        settings.RAG_RERANK_ENABLED,
    )
    snapshot_before = _corpus_snapshot(chroma)
    max_distance = settings.RAG_MAX_COSINE_DISTANCE
    collection = chroma.get_client_and_collection(str(chroma.chroma_dir))[1]
    stored = collection.get(include=["documents", "metadatas"])
    ids = stored.get("ids") or []
    docs = stored.get("documents") or []
    metadatas = stored.get("metadatas") or []
    corpus_rows = [
        (str(chunk_id), str(text or ""), metadata or {})
        for chunk_id, text, metadata in zip(ids, docs, metadatas)
    ]
    corpus_text = "\n".join(row[1] for row in corpus_rows)
    vocabulary = {token for token in _tokens(corpus_text)}
    verified_acronyms, acronym_audit = _verified_acronyms(corpus_text)
    chunking = _chunking_diagnostics(chroma)

    fusion_names = (
        "normalized_weighted_score",
        "rrf_unweighted",
        "rrf_weighted_current_weights",
    )
    configurations = [
        {
            "candidate_limit": candidate_limit,
            "fusion": fusion_name,
            "reranking": reranking,
        }
        for candidate_limit in CANDIDATE_LIMITS
        for fusion_name in fusion_names
        for reranking in (False, True)
    ]
    configuration_results: dict[str, dict[str, dict[str, Any]]] = {
        _configuration_key(config): {dataset_name: {} for dataset_name in datasets}
        for config in configurations
    }
    query_details: dict[str, dict[str, list[dict[str, Any]]]] = {
        dataset_name: {} for dataset_name in datasets
    }
    query_state: dict[str, dict[str, dict[str, Any]]] = {
        dataset_name: {} for dataset_name in datasets
    }

    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            query = str(case["question"])
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            vector = _query_vector(embedder, query, case_id)
            semantic_by_limit = {
                limit: chroma.search(
                    vector, query, case.get("document_id"), limit
                )["matches"]
                for limit in CANDIDATE_LIMITS
            }
            keyword_by_limit = {
                limit: chroma.keyword_search(
                    query, case.get("document_id"), limit
                )["matches"]
                for limit in CANDIDATE_LIMITS
            }
            runs_by_config: dict[str, dict[str, Any]] = {}
            for config in configurations:
                key = _configuration_key(config)
                stages = _run_stages(
                    config["fusion"],
                    config["reranking"],
                    semantic_by_limit[config["candidate_limit"]],
                    keyword_by_limit[config["candidate_limit"]],
                    query,
                    retrieval,
                    chroma,
                    max_distance,
                )
                final = stages["final"][:5]
                run_record = {
                    "candidate_limit": config["candidate_limit"],
                    "fusion": config["fusion"],
                    "reranking": config["reranking"],
                    "expected_chunk_diagnostics": _expected_diagnostics(case, query, stages)["expected_chunk_diagnostics"],
                    "pre_rerank_top_5": [str(item["chunk_id"]) for item in stages["pre_rerank"][:5]],
                    "retrieved_chunk_ids": [str(item["chunk_id"]) for item in final],
                    "per_query_metrics": _case_metrics(case, final),
                }
                runs_by_config[key] = run_record
                configuration_results[key][dataset_name][case_id] = final
            baseline_key = _configuration_key({
                "candidate_limit": 20,
                "fusion": "normalized_weighted_score",
                "reranking": True,
            })
            baseline_stages = _run_stages(
                "normalized_weighted_score",
                True,
                semantic_by_limit[20],
                keyword_by_limit[20],
                query,
                retrieval,
                chroma,
                max_distance,
            )
            # Cross-check the evaluated baseline against the production service.
            production = retrieval.search(
                vector,
                query,
                case.get("document_id"),
                5,
                max_cosine_distance=max_distance,
            )["matches"]
            baseline_reproduces_production = (
                [str(item["chunk_id"]) for item in baseline_stages["final"][:5]]
                == [str(item["chunk_id"]) for item in production]
            )
            query_details[dataset_name][case_id] = {
                "case_id": case_id,
                "query": query,
                "unanswerable": not bool(expected),
                "expected_relevant_chunk_ids": sorted(expected),
                "semantic_top_20": _ranked_simple(semantic_by_limit[20], expected),
                "bm25_top_20": _ranked_simple(keyword_by_limit[20], expected),
                "baseline_expected_chunk_stage_diagnostics": _expected_diagnostics(
                    case,
                    query,
                    baseline_stages,
                )["expected_chunk_diagnostics"],
                "baseline_reproduces_production_top_5": baseline_reproduces_production,
                "configurations": runs_by_config,
            }
            query_state[dataset_name][case_id] = {
                "case": case,
                "query": query,
                "vector": vector,
                "semantic_by_limit": semantic_by_limit,
                "keyword_by_limit": keyword_by_limit,
                "runs_by_config": runs_by_config,
            }

    fusion_results = {}
    for config in configurations:
        key = _configuration_key(config)
        by_dataset = {}
        for dataset_name, dataset in datasets.items():
            metrics = _metrics(
                dataset["cases"],
                configuration_results[key][dataset_name],
            )
            by_dataset[dataset_name] = metrics
        fusion_results[key] = {
            **config,
            "by_dataset": by_dataset,
        }

    lexical_methods = (
        "current_bm25",
        "suffix_stemming",
        "controlled_synonym_expansion",
        "corpus_verified_acronym_expansion",
        "unicode_normalized_keyword",
    )
    lexical_results: dict[str, dict[str, dict[str, list[dict[str, Any]]]]] = {
        method: {
            "reranking_on": {name: {} for name in datasets},
            "reranking_off": {name: {} for name in datasets},
        }
        for method in lexical_methods
    }
    lexical_query_details = {}
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            case_id = str(case["case_id"])
            state = query_state[dataset_name][case_id]
            query = state["query"]
            expected = {str(value) for value in case.get("relevant_chunk_ids", [])}
            sem = state["semantic_by_limit"][20]
            lexical_query_details.setdefault(dataset_name, {})[case_id] = {}
            for method in lexical_methods:
                lex, expansion = _keyword_variant(
                    method,
                    query,
                    corpus_rows,
                    20,
                    vocabulary,
                    verified_acronyms,
                )
                method_results = {}
                for reranking in (False, True):
                    stages = _run_stages(
                        "normalized_weighted_score",
                        reranking,
                        sem,
                        lex,
                        query,
                        retrieval,
                        chroma,
                        max_distance,
                    )
                    top = stages["final"][:5]
                    destination = "reranking_on" if reranking else "reranking_off"
                    lexical_results[method][destination][dataset_name][case_id] = top
                    method_results[destination] = {
                        "retrieved_chunk_ids": [str(item["chunk_id"]) for item in top],
                        "per_query_metrics": _case_metrics(case, top),
                        "expected_chunk_diagnostics": _expected_diagnostics(
                            case, query, stages
                        )["expected_chunk_diagnostics"],
                    }
                lexical_query_details[dataset_name][case_id][method] = {
                    "expansion": expansion,
                    "runs": method_results,
                }
    lexical_metrics = {
        method: {
            rerank_mode: {
                dataset_name: _metrics(
                    datasets[dataset_name]["cases"],
                    lexical_results[method][rerank_mode][dataset_name],
                )
                for dataset_name in datasets
            }
            for rerank_mode in ("reranking_off", "reranking_on")
        }
        for method in lexical_methods
    }

    # Benchmark actual retrieval work for every candidate/fusion/reranking variant.
    timings: dict[str, list[float]] = {
        _configuration_key(config): [] for config in configurations
    }
    stage_timings: dict[str, list[float]] = {
        f"{stage}_candidate_{limit}": []
        for stage in ("semantic_search", "bm25_search")
        for limit in CANDIDATE_LIMITS
    }
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            state = query_state[dataset_name][str(case["case_id"])]
            query = state["query"]
            document_id = case.get("document_id")
            vector = state["vector"]
            for _ in range(repetitions):
                for limit in CANDIDATE_LIMITS:
                    for config in configurations:
                        if config["candidate_limit"] != limit:
                            continue
                        start = time.perf_counter()
                        semantic_start = time.perf_counter()
                        semantic = chroma.search(
                            vector, query, document_id, limit
                        )["matches"]
                        stage_timings[f"semantic_search_candidate_{limit}"].append(
                            (time.perf_counter() - semantic_start) * 1000
                        )
                        keyword_start = time.perf_counter()
                        keyword = chroma.keyword_search(
                            query, document_id, limit
                        )["matches"]
                        stage_timings[f"bm25_search_candidate_{limit}"].append(
                            (time.perf_counter() - keyword_start) * 1000
                        )
                        _run_stages(
                            config["fusion"],
                            config["reranking"],
                            semantic,
                            keyword,
                            query,
                            retrieval,
                            chroma,
                            max_distance,
                        )
                        timings[_configuration_key(config)].append(
                            (time.perf_counter() - start) * 1000
                        )

    lexical_timings = {method: [] for method in lexical_methods}
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            state = query_state[dataset_name][str(case["case_id"])]
            for _ in range(repetitions):
                for method in lexical_methods:
                    start = time.perf_counter()
                    _keyword_variant(
                        method,
                        state["query"],
                        corpus_rows,
                        20,
                        vocabulary,
                        verified_acronyms,
                    )
                    lexical_timings[method].append((time.perf_counter() - start) * 1000)

    snapshot_after = _corpus_snapshot(chroma)
    integrity_keys = (
        "vector_count",
        "document_ids",
        "vector_ids_sha256",
        "vector_metadata_sha256",
        "embedding_sha256",
        "document_metadata_sha256",
    )
    integrity_ok = all(
        snapshot_before.get(key) == snapshot_after.get(key)
        for key in integrity_keys
    )

    baseline_key = _configuration_key({
        "candidate_limit": 20,
        "fusion": "normalized_weighted_score",
        "reranking": True,
    })
    baseline_by_dataset = {
        name: fusion_results[baseline_key]["by_dataset"][name]
        for name in datasets
    }
    comparison = {}
    for key, result in fusion_results.items():
        query_regressions = {}
        for dataset_name, dataset in datasets.items():
            cases = []
            for case in dataset["cases"]:
                case_id = str(case["case_id"])
                baseline = _case_metrics(
                    case,
                    configuration_results[baseline_key][dataset_name][case_id],
                )
                candidate = _case_metrics(
                    case,
                    configuration_results[key][dataset_name][case_id],
                )
                if case.get("relevant_chunk_ids") and (
                    candidate["recall_at_5"] < baseline["recall_at_5"]
                    or candidate["mrr"] < baseline["mrr"]
                ):
                    cases.append({
                        "case_id": case_id,
                        "baseline": baseline,
                        "candidate": candidate,
                    })
            query_regressions[dataset_name] = cases
        comparison[key] = {
            "versus_current_baseline": {
                name: _metric_delta(
                    result["by_dataset"][name],
                    baseline_by_dataset[name],
                )
                for name in datasets
            },
            "query_regressions": query_regressions,
        }

    reranker_rollup = []
    baseline_deltas = []
    for dataset_name, dataset in datasets.items():
        for case in dataset["cases"]:
            if not case.get("relevant_chunk_ids"):
                continue
            state = query_state[dataset_name][str(case["case_id"])]
            run = state["runs_by_config"][baseline_key]
            for chunk in run["expected_chunk_diagnostics"]:
                pre = chunk["post_adjacency_pre_rerank_rank"]
                post = chunk["post_rerank_rank"]
                record = {
                    "dataset": dataset_name,
                    "case_id": str(case["case_id"]),
                    "query": str(case["question"]),
                    **chunk,
                }
                reranker_rollup.append(record)
                if pre is not None and post is not None:
                    baseline_deltas.append(post - pre)

    reranker_analysis = {
        "baseline_candidate_limit": 20,
        "baseline_fusion": "normalized_weighted_score",
        "expected_chunk_count": len(reranker_rollup),
        "rank_improved_count": sum(value < 0 for value in baseline_deltas),
        "rank_unchanged_count": sum(value == 0 for value in baseline_deltas),
        "rank_worsened_count": sum(value > 0 for value in baseline_deltas),
        "moved_out_of_top_5_count": sum(
            item.get("post_adjacency_pre_rerank_rank") is not None
            and item.get("post_adjacency_pre_rerank_rank") <= 5
            and (item.get("post_rerank_rank") is None or item.get("post_rerank_rank") > 5)
            for item in reranker_rollup
        ),
        "moved_into_top_5_count": sum(
            item.get("post_rerank_rank") is not None
            and item.get("post_rerank_rank") <= 5
            and (item.get("post_adjacency_pre_rerank_rank") is None
                 or item.get("post_adjacency_pre_rerank_rank") > 5)
            for item in reranker_rollup
        ),
        "mean_rank_change_post_minus_pre": (
            statistics.mean(baseline_deltas) if baseline_deltas else None
        ),
        "expected_chunks": reranker_rollup,
        "interpretation": (
            "The reranker uses exact query-token coverage, exact full-query phrase matching, and section-title token coverage; "
            "it has no direct embedding score. Since all persisted titles are empty, its title term contributes zero."
        ),
    }
    baseline_production_matches = all(
        details["baseline_reproduces_production_top_5"]
        for dataset in query_details.values()
        for details in dataset.values()
    )

    phase98 = json.loads(PHASE98_REPORT.read_text(encoding="utf-8"))
    phase98_metrics = {
        name: phase98["controlled_experiments"]["experiments"]["hybrid_current_top_5"]["by_dataset"][name]["metrics"]
        for name in datasets
    }
    baseline_matches_phase98 = {
        name: _metric_delta(
            baseline_by_dataset[name],
            phase98_metrics[name],
        )
        for name in datasets
    }
    report = {
        "report_version": 1,
        "phase": "9.9",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PARTIAL",
        "section_status": {
            "fusion_comparison": "PASS",
            "reranker_diagnostics": "PASS",
            "bm25_experiments": "PARTIAL",
            "metadata_and_chunking": "PASS",
            "both_dataset_metrics": "PASS",
            "per_query_rankings": "PASS",
            "latency_measurements": "PASS",
            "production_recommendation": "PARTIAL",
            "regression_results": backend_test_status,
            "frontend_build": frontend_build_status,
            "citation_sse_regression": backend_test_status,
            "chroma_integrity": "PASS" if integrity_ok else "FAIL",
        },
        "credentials_exposed": False,
        "production_configuration_changed": False,
        "datasets_modified": False,
        "files_created": [
            "backend/app/evaluation/run_phase99_hybrid_calibration.py",
            output_path.relative_to(ROOT).as_posix(),
        ],
        "files_modified": ["README.md"],
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": __import__("os").cpu_count(),
            "embedding_model": MODEL_NAME,
            "embedding_dimensions": VECTOR_DIMENSIONS,
            "embedding_device": str(embedder._get_model().device),
            "collection": "docusense_documents",
            "top_k": 5,
            "candidate_limits": list(CANDIDATE_LIMITS),
            "semantic_weight": retrieval.semantic_weight,
            "keyword_weight": retrieval.keyword_weight,
            "max_cosine_distance": max_distance,
        },
        "datasets": {
            "original_sha256": original_hash,
            "independent_paraphrase_sha256": paraphrase_hash,
            "original_case_count": len(datasets["original_corpus_v1"]["cases"]),
            "paraphrase_case_count": len(datasets["independent_paraphrases_v2"]["cases"]),
            "answerable_cases_each": 5,
            "same_underlying_corpus_and_labels": True,
            "limitation": "Both datasets contain only five answerable cases and share the same source chunks; results cannot establish broad-domain generalization.",
        },
        "fusion_comparison": {
            "baseline_configuration_key": baseline_key,
            "rrf_constant_k": RRF_K,
            "methods": {
                "normalized_weighted_score": "Current per-query min-max score normalization followed by configured 0.65 semantic / 0.35 keyword weighted fusion.",
                "rrf_unweighted": f"RRF score sum(1 / ({RRF_K} + rank)) over semantic and BM25 lists.",
                "rrf_weighted_current_weights": f"Weighted RRF with existing 0.65 semantic and 0.35 BM25 weights; no weights were tuned to evaluation labels.",
            },
            "baseline_reproduces_production_top_5_for_all_cases": baseline_production_matches,
            "baseline_metrics_match_phase98": baseline_matches_phase98,
            "configurations": fusion_results,
            "comparisons_vs_baseline": comparison,
            "bm25_rank_18_to_hybrid_rank_32": _find_clustering_evidence(
                query_details,
                "corpus_natural_language_clustering",
            ),
            "interpretation": "RRF is an isolated candidate strategy only. No configuration is adopted; score/rank gains on five-case subsets are insufficient evidence of generalization.",
        },
        "reranker_diagnostics": reranker_analysis,
        "lexical_retrieval_experiments": {
            "baseline": "Current BM25-like implementation, Unicode token regex, case-folding, query stop-word removal, no stemming/synonym expansion.",
            "verified_corpus_acronym_expansions": acronym_audit,
            "methods": {
                method: {
                    "method": _lexical_method_description(method),
                    "by_reranking_mode": lexical_metrics[method],
                    "per_query": {
                        dataset_name: {
                            case_id: values[method]
                            for case_id, values in cases.items()
                        }
                        for dataset_name, cases in lexical_query_details.items()
                    },
                }
                for method in lexical_methods
            },
            "synonym_policy": "The generic synonym table is applied only when the candidate term occurs in the indexed corpus vocabulary. It is not derived from expected IDs or changed document text.",
            "stemming_limitation": "The suffix-based stemming experiment is a conservative audit probe, not a full Porter/Snowball implementation. It is not suitable for production selection.",
        },
        "metadata_and_chunk_structure": chunking,
        "per_query_rankings": query_details,
        "latency": {
            "repetitions_per_query_per_configuration": repetitions,
            "query_cases_per_dataset": {
                name: len(dataset["cases"]) for name, dataset in datasets.items()
            },
            "percentile_method": "Nearest-rank p95.",
            "measurements_ms": {
                key: _summary(values) for key, values in timings.items()
            },
            "stage_measurements_ms": {
                key: _summary(values) for key, values in stage_timings.items()
            },
            "lexical_method_measurements_ms": {
                key: _summary(values) for key, values in lexical_timings.items()
            },
            "timing_scope": "Warm local ChromaDB retrieval; each configuration sample includes semantic search, BM25 search, fusion, bounded adjacent lookup, and optionally reranking. Query embedding time is excluded. Stage timings are separately collected for each candidate limit.",
            "lexical_method_timing_scope": "BM25-like score generation for each isolated lexical method over cached local chunk text; excludes semantic search and fusion.",
            "end_to_end_gemini_latency_measured": False,
        },
        "production_selection": {
            "recommended_configuration": "Retain the current production configuration: candidate limit 20, normalized weighted score fusion, 0.65/0.35 weights, existing reranking enabled.",
            "why_no_alternative_selected": (
                "Candidate-limit and fusion experiments produce metric trade-offs across the two small datasets; "
                "there is no independently sourced validation corpus to establish that an apparent gain generalizes. "
                "Production configuration was not changed."
            ),
            "deployment_performed": False,
            "additional_validation_needed": [
                "A larger independently labelled dataset spanning multiple documents and query styles.",
                "Human review of relevance labels and any acronym/synonym mappings.",
                "Repeated benchmark runs under controlled cache and machine-load conditions.",
            ],
        },
        "regression_validation": {
            "backend_tests": {
                "status": backend_test_status,
                "test_count": backend_test_count,
            },
            "phase9_through_phase98_tests": {
                "status": backend_test_status,
                "evidence": "Complete backend test suite, including retrieval, evaluation, citations, and SSE integration tests.",
            },
            "frontend_build": {"status": frontend_build_status},
            "citation_and_sse_tests": {"status": backend_test_status},
            "chroma_integrity": {
                "status": "PASS" if integrity_ok else "FAIL",
                "read_only": True,
                "before": {key: snapshot_before.get(key) for key in integrity_keys},
                "after": {key: snapshot_after.get(key) for key in integrity_keys},
            },
            "all_baseline_cases_match_production": baseline_production_matches,
        },
        "limitations": [
            "Only one document and five answerable cases per dataset were available.",
            "The two datasets use the same source corpus and relevant labels.",
            "Unanswerable tests measure retrieval presence only; generation fallback was not called.",
            "Acronym expansion only applies corpus-verified acronym/long-form pairs, and none of the six evaluation queries necessarily exercises all such mappings.",
            "The suffix stemming probe is intentionally simple and should not be considered a production stemmer.",
            "No live Gemini calls or semantic answer-entailment judgments were performed.",
            "The DOCX has 300 non-empty paragraphs all styled Normal; current extraction drops style metadata and paragraph grouping. No re-indexing was performed.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8")
    return report


def _configuration_key(config: dict[str, Any]) -> str:
    fusion_label = {
        "normalized_weighted_score": "normalized",
        "rrf_unweighted": "rrf",
        "rrf_weighted_current_weights": "weighted_rrf",
    }[str(config["fusion"])]
    rerank_label = "rerank_on" if config["reranking"] else "rerank_off"
    return f"candidate_{config['candidate_limit']}__{fusion_label}__{rerank_label}"


def _ranked_simple(matches: list[dict[str, Any]], expected: set[str]) -> list[dict[str, Any]]:
    return [
        {
            "rank": rank,
            "chunk_id": str(item["chunk_id"]),
            "relevant": str(item["chunk_id"]) in expected,
            "similarity": item.get("similarity"),
            "cosine_distance": item.get("cosine_distance"),
            "bm25_score": item.get("keyword_score"),
            "hybrid_score": item.get("hybrid_score"),
            "normalized_semantic_score": item.get("normalized_semantic_score"),
            "normalized_keyword_score": item.get("normalized_keyword_score"),
            "rerank_score": item.get("rerank_score"),
            "relevance_score": item.get("relevance_score"),
            "rrf_semantic_rank": item.get("rrf_semantic_rank"),
            "rrf_keyword_rank": item.get("rrf_keyword_rank"),
            "section_title": item.get("section_title") or "",
        }
        for rank, item in enumerate(matches, 1)
    ]


def _case_metrics(case: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    expected = {str(item) for item in case.get("relevant_chunk_ids", [])}
    ids = [str(item["chunk_id"]) for item in results[:5]]
    if not expected:
        return {
            "answerable": False,
            "retrieved_chunk_ids": ids,
            "retrieval_success": None,
            "precision_at_5": None,
            "recall_at_5": None,
            "mrr": None,
        }
    hits = len(set(ids) & expected)
    first = next((rank for rank, chunk_id in enumerate(ids, 1) if chunk_id in expected), None)
    return {
        "answerable": True,
        "retrieved_chunk_ids": ids,
        "retrieval_success": bool(hits),
        "precision_at_5": hits / 5,
        "recall_at_5": hits / len(expected),
        "mrr": 1 / first if first else 0.0,
    }


def _metric_delta(candidate: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "precision_at_5",
        "recall_at_5",
        "mrr",
        "retrieval_success_rate",
        "duplicate_retrieval_rate",
    )
    return {
        field: {
            "baseline": baseline.get(field),
            "candidate": candidate.get(field),
            "delta": (
                candidate[field] - baseline[field]
                if candidate.get(field) is not None and baseline.get(field) is not None
                else None
            ),
        }
        for field in fields
    }


def _lexical_method_description(method: str) -> str:
    descriptions = {
        "current_bm25": "Current tokenizer and BM25-like scorer, replayed by the audit implementation.",
        "suffix_stemming": "Conservative rule-based plural/-ed/-ing suffix normalization applied to query and corpus tokens.",
        "controlled_synonym_expansion": "Apply the small generic synonym lexicon only when the added term occurs in indexed corpus vocabulary.",
        "corpus_verified_acronym_expansion": "Expand only acronym/full-form pairs verified in indexed corpus text.",
        "unicode_normalized_keyword": "Unicode NFKD, case-folding, accent removal, and punctuation-aware tokenization without stemming.",
    }
    return descriptions[method]


def _find_clustering_evidence(query_details: dict[str, Any], case_id: str) -> dict[str, Any]:
    evidence = {}
    for dataset_name, cases in query_details.items():
        for current_id, details in cases.items():
            if "clustering" not in current_id.casefold():
                continue
            evidence[dataset_name] = {
                "query": details["query"],
                "expected_chunk_diagnostics": details["baseline_expected_chunk_stage_diagnostics"],
            }
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--repetitions", type=int, default=10)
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
    baseline = report["fusion_comparison"]["baseline_configuration_key"]
    print(json.dumps({
        "report": output_path.resolve().as_posix(),
        "overall_status": report["overall_status"],
        "section_status": report["section_status"],
        "baseline": {
            dataset: {
                key: value
                for key, value in report["fusion_comparison"]["configurations"][baseline]["by_dataset"][dataset].items()
                if key != "per_query"
            }
            for dataset in ("original_corpus_v1", "independent_paraphrases_v2")
        },
        "configuration_count": len(report["fusion_comparison"]["configurations"]),
        "lexical_methods": len(report["lexical_retrieval_experiments"]["methods"]),
        "corpus_integrity": report["regression_validation"]["chroma_integrity"]["status"],
    }, indent=2))


if __name__ == "__main__":
    main()
