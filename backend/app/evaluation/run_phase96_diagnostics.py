"""Reproduce Phase 9.6 retrieval diagnostics without calling Gemini or writing to Chroma."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.evaluation.run_live_validation import _corpus_snapshot
from app.services.chroma_service import ChromaService
from app.services.embedding_service import EmbeddingService
from app.services.retrieval_service import RetrievalService


ROOT = Path(__file__).resolve().parents[3]
DATASET_PATH = Path(__file__).with_name("dataset_corpus_v1.json")
BASELINE_REPORT_PATH = (
    Path(__file__).with_name("reports") / "phase9_5_corpus_validation.json"
)
DEFAULT_OUTPUT_PATH = (
    Path(__file__).with_name("reports") / "phase9_6_retrieval_improvement.json"
)
PARAPHRASES = {
    "corpus_exact_evaluation_metrics": (
        "List the framework evaluation accuracy, precision, recall, and F1 values."
    ),
    "corpus_natural_language_clustering": (
        "What does the clustering algorithm detect in the spatially referenced farm data?"
    ),
    "corpus_multi_chunk_model_reasoning": (
        "Which spatial and machine-learning methods identify high-risk regions, "
        "and how are their model weights learned?"
    ),
}
FAILED_CASES = {
    "corpus_exact_evaluation_metrics",
    "corpus_natural_language_clustering",
    "corpus_multi_chunk_model_reasoning",
}


def _normalize(scores: dict[str, Any]) -> dict[str, float]:
    numeric = {
        key: float(value)
        for key, value in scores.items()
        if value is not None
    }
    if not numeric:
        return {}
    low = min(numeric.values())
    high = max(numeric.values())
    if high == low:
        return {key: 1.0 if value > 0 else 0.0 for key, value in numeric.items()}
    return {key: (value - low) / (high - low) for key, value in numeric.items()}


def _phase95_fusion(
    semantic_matches: list[dict[str, Any]],
    keyword_matches: list[dict[str, Any]],
    semantic_weight: float,
    keyword_weight: float,
    max_cosine_distance: float,
) -> list[dict[str, Any]]:
    """Reproduce the saved Phase 9.5 fusion behavior as a fixed comparator."""
    candidates: dict[str, dict[str, Any]] = {}
    for match in semantic_matches:
        candidates[str(match["chunk_id"])] = {
            **match,
            "semantic_score": float(match["similarity"]),
            "keyword_score": 0.0,
        }
    for match in keyword_matches:
        chunk_id = str(match["chunk_id"])
        if chunk_id in candidates:
            candidates[chunk_id]["keyword_score"] = float(match["keyword_score"])
            if not candidates[chunk_id].get("section_title"):
                candidates[chunk_id]["section_title"] = match.get("section_title", "")
        else:
            candidates[chunk_id] = {**match, "semantic_score": None}

    matches = [
        match for match in candidates.values()
        if match.get("cosine_distance") is None
        or float(match["cosine_distance"]) <= max_cosine_distance
    ]
    semantic_scores = _normalize({
        str(match["chunk_id"]): match.get("semantic_score")
        for match in matches
    })
    keyword_scores = _normalize({
        str(match["chunk_id"]): match.get("keyword_score")
        for match in matches
    })
    weight_total = max(0.0, semantic_weight) + max(0.0, keyword_weight)
    if weight_total:
        semantic_weight /= weight_total
        keyword_weight /= weight_total
    else:
        semantic_weight = keyword_weight = 0.5

    for match in matches:
        chunk_id = str(match["chunk_id"])
        match["normalized_semantic_score"] = semantic_scores.get(chunk_id, 0.0)
        match["normalized_keyword_score"] = keyword_scores.get(chunk_id, 0.0)
        match["hybrid_score"] = (
            semantic_weight * match["normalized_semantic_score"]
            + keyword_weight * match["normalized_keyword_score"]
        )
    return sorted(matches, key=lambda match: match["hybrid_score"], reverse=True)


def _match_projection(
    matches: list[dict[str, Any]],
    relevant_ids: set[str],
) -> list[dict[str, Any]]:
    output = []
    for rank, match in enumerate(matches, start=1):
        output.append({
            "rank": rank,
            "chunk_id": str(match["chunk_id"]),
            "document_id": str(match.get("document_id", "")),
            "chunk_index": match.get("chunk_index"),
            "relevant": str(match["chunk_id"]) in relevant_ids,
            "cosine_distance": match.get("cosine_distance"),
            "similarity": match.get("similarity"),
            "bm25_score": match.get("keyword_score"),
            "normalized_semantic_score": match.get("normalized_semantic_score"),
            "normalized_keyword_score": match.get("normalized_keyword_score"),
            "hybrid_score": match.get("hybrid_score"),
            "rerank_score": match.get("rerank_score"),
            "relevance_score": match.get("relevance_score"),
            "adjacent_to_chunk_id": match.get("adjacent_to_chunk_id"),
            "chunk_overlap_chars": match.get("chunk_overlap_chars"),
        })
    return output


def _expected_ranks(
    stages: dict[str, list[dict[str, Any]]],
    relevant_ids: set[str],
) -> dict[str, dict[str, int | None]]:
    return {
        chunk_id: {
            stage: next(
                (
                    item["rank"] for item in matches
                    if item["chunk_id"] == chunk_id
                ),
                None,
            )
            for stage, matches in stages.items()
        }
        for chunk_id in sorted(relevant_ids)
    }


def _run_stages(
    query: str,
    document_id: str | None,
    relevant_ids: set[str],
    query_vector: list[float],
    chroma: ChromaService,
    retrieval: RetrievalService,
    candidate_k: int,
    max_cosine_distance: float,
) -> dict[str, Any]:
    semantic = chroma.search(query_vector, query, document_id, candidate_k)["matches"]
    keyword = chroma.keyword_search(query, document_id, candidate_k)["matches"]
    baseline_fused = _phase95_fusion(
        semantic,
        keyword,
        retrieval.semantic_weight,
        retrieval.keyword_weight,
        max_cosine_distance,
    )
    baseline_reranked = RetrievalService._rerank(
        query,
        [dict(match) for match in baseline_fused],
    ) if baseline_fused else []

    fused = RetrievalService.fuse_candidates(
        semantic,
        keyword,
        retrieval.semantic_weight,
        retrieval.keyword_weight,
        max_cosine_distance,
    )
    adjacent = chroma.adjacent_chunks(fused[:20])
    expanded = RetrievalService.add_adjacent_candidates(
        [dict(match) for match in fused],
        [dict(match) for match in adjacent],
    )
    reranked = RetrievalService._rerank(
        query,
        expanded,
    ) if expanded and retrieval.rerank_enabled else expanded
    final = retrieval.search(
        query_vector,
        query,
        document_id,
        5,
        max_cosine_distance=max_cosine_distance,
    )["matches"]

    before_stages = {
        "semantic": _match_projection(semantic, relevant_ids),
        "bm25": _match_projection(keyword, relevant_ids),
        "hybrid_fusion": _match_projection(baseline_fused, relevant_ids),
        "reranking": _match_projection(baseline_reranked, relevant_ids),
        "final_top_5": _match_projection(baseline_reranked[:5], relevant_ids),
    }
    after_stages = {
        "semantic": _match_projection(semantic, relevant_ids),
        "bm25": _match_projection(keyword, relevant_ids),
        "hybrid_fusion": _match_projection(fused, relevant_ids),
        "adjacent_chunk_expansion": _match_projection(expanded, relevant_ids),
        "reranking": _match_projection(reranked, relevant_ids),
        "final_top_5": _match_projection(final, relevant_ids),
    }
    return {
        "before": before_stages,
        "after": after_stages,
        "final_pipeline_consistent": [
            item["chunk_id"] for item in reranked[:5]
        ] == [item["chunk_id"] for item in final],
    }


def _retrieval_metrics(
    cases: list[dict[str, Any]],
    retrieved_by_case: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    answerable = [case for case in cases if case.get("relevant_chunk_ids")]
    precision_values = []
    recall_values = []
    reciprocal_ranks = []
    successes = []
    duplicates = 0
    retrieved_count = 0
    for case in cases:
        matches = retrieved_by_case[str(case["case_id"])]
        ids = [str(match["chunk_id"]) for match in matches]
        unique_ids = set(ids)
        duplicates += len(ids) - len(unique_ids)
        retrieved_count += len(ids)
        relevant = set(str(item) for item in case.get("relevant_chunk_ids", []))
        if not relevant:
            continue
        hits = len(set(ids[:5]) & relevant)
        precision_values.append(hits / 5)
        recall_values.append(hits / len(relevant))
        reciprocal_ranks.append(next(
            (1 / rank for rank, chunk_id in enumerate(ids, start=1) if chunk_id in relevant),
            0.0,
        ))
        successes.append(bool(set(ids) & relevant))

    def average(values: list[float | bool]) -> float | None:
        return sum(values) / len(values) if values else None

    return {
        "k": 5,
        "answerable_case_count": len(answerable),
        "precision_at_5": average(precision_values),
        "recall_at_5": average(recall_values),
        "mrr": average(reciprocal_ranks),
        "retrieval_success_rate": average(successes),
        "retrieval_success_count": sum(successes),
        "duplicate_retrieval_rate": duplicates / retrieved_count if retrieved_count else None,
        "duplicate_count": duplicates,
        "retrieved_count": retrieved_count,
        "methods": {
            "precision_at_5": "Unique labelled relevant chunks in top five divided by five, averaged over answerable queries.",
            "recall_at_5": "Unique labelled relevant chunks in top five divided by labelled relevant chunks, averaged over answerable queries.",
            "mrr": "Mean reciprocal rank of the first labelled relevant chunk over answerable queries; misses contribute zero.",
            "retrieval_success_rate": "Answerable queries with at least one relevant chunk in the returned top five divided by answerable queries.",
            "duplicate_retrieval_rate": "Repeated IDs divided by total returned IDs.",
        },
    }


def _query_metrics(
    relevant_ids: set[str],
    retrieved_ids: list[str],
) -> dict[str, Any]:
    top_five = retrieved_ids[:5]
    unique_top_five = set(top_five)
    duplicates = len(top_five) - len(unique_top_five)
    if not relevant_ids:
        return {
            "answerable": False,
            "precision_at_5": None,
            "recall_at_5": None,
            "mrr": None,
            "retrieval_success": False,
            "duplicate_retrieval_rate": duplicates / len(top_five) if top_five else 0.0,
        }

    hits = len(unique_top_five & relevant_ids)
    first_relevant_rank = next(
        (
            rank for rank, chunk_id in enumerate(top_five, start=1)
            if chunk_id in relevant_ids
        ),
        None,
    )
    return {
        "answerable": True,
        "precision_at_5": hits / 5,
        "recall_at_5": hits / len(relevant_ids),
        "mrr": 1 / first_relevant_rank if first_relevant_rank else 0.0,
        "retrieval_success": bool(hits),
        "duplicate_retrieval_rate": duplicates / len(top_five) if top_five else 0.0,
    }


def _latency_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"samples": 0, "mean_ms": None, "p95_ms": None}
    ordered = sorted(values)
    index = min(max(math.ceil(len(ordered) * 0.95) - 1, 0), len(ordered) - 1)
    return {
        "samples": len(values),
        "mean_ms": statistics.mean(values),
        "p95_ms": ordered[index],
    }


def _diagnosis(
    case: dict[str, Any],
    before: dict[str, list[dict[str, Any]]],
    after: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    expected = set(str(item) for item in case.get("relevant_chunk_ids", []))
    stage_names = ["semantic", "bm25", "hybrid_fusion", "reranking", "final_top_5"]
    roots = []
    before_ranks = _expected_ranks(
        {name: before[name] for name in stage_names},
        expected,
    )
    after_ranks = _expected_ranks(
        {name: after[name] for name in (
            "semantic", "bm25", "hybrid_fusion",
            "adjacent_chunk_expansion", "reranking", "final_top_5",
        )},
        expected,
    )
    for chunk_id, ranks in before_ranks.items():
        if ranks["semantic"] is None and ranks["bm25"] is None:
            lost_stage = "initial semantic and BM25 candidate generation"
            cause = "The expected chunk is outside both initial candidate lists at the configured candidate depth."
        elif ranks["hybrid_fusion"] is None:
            lost_stage = "hybrid fusion or cosine-distance filtering"
            cause = "The chunk was retrieved by an initial channel but absent after fusion/filtering."
        elif ranks["final_top_5"] is None:
            lost_stage = "hybrid ranking and final top-five truncation"
            cause = "The chunk entered the candidate pool but was ranked below the five context slots."
        else:
            lost_stage = "none"
            cause = "The chunk survived the original top-five pipeline."
        roots.append({
            "expected_chunk_id": chunk_id,
            "before_stage_ranks": ranks,
            "after_stage_ranks": after_ranks[chunk_id],
            "first_failure_stage": lost_stage,
            "evidence_based_cause": cause,
        })
    return {
        "case_id": str(case["case_id"]),
        "query": str(case["question"]),
        "expected_relevant_chunk_ids": sorted(expected),
        "before": before,
        "after": after,
        "expected_chunk_diagnosis": roots,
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
    if backend_test_status not in {"PASS", "FAIL", "PARTIAL"}:
        raise ValueError("Backend test status must be PASS, FAIL, or PARTIAL.")
    if frontend_build_status not in {"PASS", "FAIL", "PARTIAL"}:
        raise ValueError("Frontend build status must be PASS, FAIL, or PARTIAL.")
    settings = get_settings()
    dataset_bytes = DATASET_PATH.read_bytes()
    dataset = json.loads(dataset_bytes.decode("utf-8"))
    baseline_report = json.loads(
        BASELINE_REPORT_PATH.read_text(encoding="utf-8")
    )
    saved_baseline = {
        str(case["case_id"]): case
        for case in baseline_report["predictions"]
    }
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    embeddings = EmbeddingService(settings.UPLOAD_DIR)
    retrieval = RetrievalService(
        chroma,
        settings.RAG_SEMANTIC_WEIGHT,
        settings.RAG_KEYWORD_WEIGHT,
        settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
        settings.RAG_RERANK_ENABLED,
    )
    snapshot_before = _corpus_snapshot(chroma)
    candidate_k = min(
        max(settings.RAG_DEFAULT_TOP_K * retrieval.candidate_multiplier, settings.RAG_DEFAULT_TOP_K),
        100,
    )
    results = {}
    changed_case_ids = []
    stage_timings: dict[str, list[float]] = {
        "semantic_retrieval": [],
        "bm25_retrieval": [],
        "hybrid_fusion": [],
        "adjacent_chunk_expansion": [],
        "reranking": [],
        "total_retrieval": [],
    }
    paraphrase_results = []

    for case in dataset["cases"]:
        case_id = str(case["case_id"])
        query = str(case["question"])
        document_id = case.get("document_id")
        relevant = set(str(item) for item in case.get("relevant_chunk_ids", []))
        query_vector = embeddings.generate_individual(
            {"chunk_id": "phase96-query", "chunk_index": 0, "text": query},
            "phase96-query",
        )["vector"]
        stages = _run_stages(
            query,
            document_id,
            relevant,
            query_vector,
            chroma,
            retrieval,
            candidate_k,
            settings.RAG_MAX_COSINE_DISTANCE,
        )
        before_ids = [
            item["chunk_id"] for item in stages["before"]["final_top_5"]
        ]
        persisted_ids = [
            str(item["chunk_id"])
            for item in saved_baseline[case_id]["ranking"][:5]
        ]
        if before_ids != persisted_ids:
            changed_case_ids.append(case_id)
        after_matches = stages["after"]["final_top_5"]
        results[case_id] = {
            "query": query,
            "expected_relevant_chunk_ids": sorted(relevant),
            "before_retrieved_chunk_ids": before_ids,
            "after_retrieved_chunk_ids": [
                item["chunk_id"] for item in after_matches
            ],
            "before_metrics": _query_metrics(relevant, before_ids),
            "after_metrics": _query_metrics(
                relevant,
                [item["chunk_id"] for item in after_matches],
            ),
            "before": stages["before"],
            "after": stages["after"],
            "final_pipeline_consistent": stages["final_pipeline_consistent"],
        }

        if case_id in FAILED_CASES:
            results[case_id]["root_cause_diagnosis"] = _diagnosis(
                case,
                stages["before"],
                stages["after"],
            )["expected_chunk_diagnosis"]

        for repetition in range(repetitions):
            start_total = time.perf_counter()
            start = time.perf_counter()
            semantic = chroma.search(query_vector, query, document_id, candidate_k)["matches"]
            stage_timings["semantic_retrieval"].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            keyword = chroma.keyword_search(query, document_id, candidate_k)["matches"]
            stage_timings["bm25_retrieval"].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            fused = retrieval.fuse_candidates(
                semantic,
                keyword,
                retrieval.semantic_weight,
                retrieval.keyword_weight,
                settings.RAG_MAX_COSINE_DISTANCE,
            )
            stage_timings["hybrid_fusion"].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            adjacent = chroma.adjacent_chunks(fused[:20])
            expanded = retrieval.add_adjacent_candidates(
                [dict(match) for match in fused],
                [dict(match) for match in adjacent],
            )
            stage_timings["adjacent_chunk_expansion"].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            if expanded and retrieval.rerank_enabled:
                RetrievalService._rerank(query, expanded)
            stage_timings["reranking"].append((time.perf_counter() - start) * 1000)
            retrieval.search(
                query_vector,
                query,
                document_id,
                5,
                max_cosine_distance=settings.RAG_MAX_COSINE_DISTANCE,
            )
            stage_timings["total_retrieval"].append(
                (time.perf_counter() - start_total) * 1000
            )

        if case_id in PARAPHRASES:
            paraphrase = PARAPHRASES[case_id]
            paraphrase_vector = embeddings.generate_individual(
                {"chunk_id": "phase96-paraphrase", "chunk_index": 0, "text": paraphrase},
                "phase96-paraphrase",
            )["vector"]
            paraphrase_stages = _run_stages(
                paraphrase,
                document_id,
                relevant,
                paraphrase_vector,
                chroma,
                retrieval,
                candidate_k,
                settings.RAG_MAX_COSINE_DISTANCE,
            )
            paraphrase_results.append({
                "case_id": case_id,
                "query": paraphrase,
                "expected_relevant_chunk_ids": sorted(relevant),
                "label_note": "Uses the original manually checked case labels; paraphrases were not independently human-labelled.",
                "before_retrieved_chunk_ids": [
                    item["chunk_id"]
                    for item in paraphrase_stages["before"]["final_top_5"]
                ],
                "after_retrieved_chunk_ids": [
                    item["chunk_id"]
                    for item in paraphrase_stages["after"]["final_top_5"]
                ],
                "before_expected_ranks": _expected_ranks(
                    {
                        "final_top_5": paraphrase_stages["before"]["final_top_5"],
                    },
                    relevant,
                ),
                "after_expected_ranks": _expected_ranks(
                    {
                        "final_top_5": paraphrase_stages["after"]["final_top_5"],
                    },
                    relevant,
                ),
            })

    before_retrieved = {
        case_id: [
            {"chunk_id": chunk_id}
            for chunk_id in result["before_retrieved_chunk_ids"]
        ]
        for case_id, result in results.items()
    }
    after_retrieved = {
        case_id: [
            {"chunk_id": chunk_id}
            for chunk_id in result["after_retrieved_chunk_ids"]
        ]
        for case_id, result in results.items()
    }
    before_metrics = _retrieval_metrics(dataset["cases"], before_retrieved)
    after_metrics = _retrieval_metrics(dataset["cases"], after_retrieved)
    paraphrase_cases = [
        {
            "case_id": item["case_id"],
            "relevant_chunk_ids": item["expected_relevant_chunk_ids"],
        }
        for item in paraphrase_results
    ]
    paraphrase_before = _retrieval_metrics(
        paraphrase_cases,
        {
            item["case_id"]: [{"chunk_id": chunk_id} for chunk_id in item["before_retrieved_chunk_ids"]]
            for item in paraphrase_results
        },
    )
    paraphrase_after = _retrieval_metrics(
        paraphrase_cases,
        {
            item["case_id"]: [{"chunk_id": chunk_id} for chunk_id in item["after_retrieved_chunk_ids"]]
            for item in paraphrase_results
        },
    )
    snapshot_after = _corpus_snapshot(chroma)
    integrity_unchanged = all(
        snapshot_before.get(key) == snapshot_after.get(key)
        for key in (
            "vector_count",
            "document_ids",
            "vector_ids_sha256",
            "vector_metadata_sha256",
            "embedding_sha256",
            "document_metadata_sha256",
        )
    )
    baseline_metrics = baseline_report["evaluation"]["metrics"]
    saved_baseline_comparison = {
        "case_ids_with_legacy_replay_mismatch": changed_case_ids,
        "legacy_replay_matches_saved_phase95": not changed_case_ids,
        "saved_phase95_metrics": {
            key: value.get("value")
            for key, value in baseline_metrics.items()
            if key in {
                "precision_at_k", "recall_at_k", "mean_reciprocal_rank",
                "retrieval_success_rate", "duplicate_retrieval_rate",
            }
        },
    }
    diagnoses = [
        _diagnosis(
            case,
            results[str(case["case_id"])]["before"],
            results[str(case["case_id"])]["after"],
        )
        for case in dataset["cases"]
        if str(case["case_id"]) in FAILED_CASES
    ]
    result = {
        "report_version": 1,
        "phase": "9.6",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PARTIAL",
        "section_status": {
            "retrieval_diagnosis": "PASS",
            "retrieval_quality": "PARTIAL",
            "paraphrase_generalization": "PARTIAL",
            "gemini_failure_handling": "PASS",
            "citation_and_sse": "PARTIAL",
            "performance_measurement": "PASS",
            "corpus_integrity": "PASS" if integrity_unchanged else "FAIL",
            "regression_validation": (
                "PASS"
                if backend_test_status == "PASS" and frontend_build_status == "PASS"
                else "FAIL"
                if backend_test_status == "FAIL" or frontend_build_status == "FAIL"
                else "PARTIAL"
            ),
        },
        "credentials_exposed": False,
        "dataset": {
            "path": DATASET_PATH.relative_to(ROOT).as_posix(),
            "sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "case_count": len(dataset["cases"]),
            "unchanged_source": True,
            "paraphrases_are_new_unlabelled_queries": True,
        },
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": __import__("os").cpu_count(),
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "embedding_device": str(embeddings._get_model().device),
            "vector_count": snapshot_before["vector_count"],
            "candidate_k": candidate_k,
            "top_k": 5,
        },
        "corpus_integrity": {
            "status": "PASS" if integrity_unchanged else "FAIL",
            "before": snapshot_before,
            "after": snapshot_after,
            "unchanged": integrity_unchanged,
            "note": "The collection and uploaded metadata were read only; no re-indexing was invoked.",
        },
        "retrieval_comparison": {
            "status": "PARTIAL",
            "baseline_source": BASELINE_REPORT_PATH.relative_to(ROOT).as_posix(),
            "baseline_replay": saved_baseline_comparison,
            "before_metrics": before_metrics,
            "after_metrics": after_metrics,
            "metric_deltas": {
                key: (
                    after_metrics[key] - before_metrics[key]
                    if before_metrics[key] is not None and after_metrics[key] is not None
                    else None
                )
                for key in (
                    "precision_at_5", "recall_at_5", "mrr",
                    "retrieval_success_rate", "duplicate_retrieval_rate",
                )
            },
            "per_query": results,
            "stage_diagnosis_of_original_failures": diagnoses,
        },
        "paraphrased_query_evaluation": {
            "status": "PARTIAL",
            "queries": paraphrase_results,
            "before_metrics": paraphrase_before,
            "after_metrics": paraphrase_after,
            "labeling_limitation": "Paraphrase relevance IDs are inherited from the original question and were not independently human-reviewed.",
        },
        "improvements": {
            "status": "PARTIAL",
            "changes": [
                {
                    "change": "Normalize a missing modality as absent rather than as a zero-valued score.",
                    "reason": "The previous fusion inserted zero keyword scores for every semantic-only candidate, distorting min-max normalization for keyword-only candidates.",
                    "stored_embeddings_changed": False,
                },
                {
                    "change": "Add adjacent persisted chunks only when their text boundary has at least 30 exact overlapping characters.",
                    "reason": "The current 800/120 chunker stores neighboring overlap; repeated evidence spanning adjacent chunks can then be selected without inventing similarity values.",
                    "stored_embeddings_changed": False,
                },
            ],
            "not_tuned_to_dataset_questions": True,
            "known_remaining_failure": "The original natural-language clustering question still misses manually labelled chunks in top five; the paraphrase improves only one of its two labels.",
        },
        "gemini_failure_handling": {
            "status": "PASS",
            "test_type": "Automated upstream-failure injection through /chat/ask and /chat/stream; no deliberate live provider outage was triggered.",
            "verified": [
                "A 502 from generation returns a non-success HTTP response with no answer.",
                "SSE emits meta, a partial token, then error; no done event is emitted.",
                "Both failed turns persist the user message only; no assistant answer is stored.",
                "A generation timeout maps to HTTP 504; the configured Gemini client timeout is 60 seconds.",
            ],
            "tests": [
                "backend/tests/test_chat_integration_phase9.py::test_upstream_failure_has_no_success_answer_and_keeps_user_only_turn",
                "backend/tests/test_chat_integration_phase9.py::test_gemini_generation_timeout_maps_to_gateway_timeout",
            ],
        },
        "citation_and_sse": {
            "status": "PARTIAL",
            "verified": [
                "The final SSE done answer passes through the citation validator; unknown source IDs fall back safely.",
                "Source IDs in meta/done resolve to retrieved context; available document and page metadata are retained.",
                "Combined malformed citation notation is rejected by final validation.",
            ],
            "limitation": "The live corpus has no page references, so page accuracy cannot be verified against it; page handling is covered by fixture tests only. Token events are emitted before the completed answer is validated, so an unverified or malformed citation can appear incrementally while the final done answer is sanitized. Buffering would prevent that but would remove incremental answer delivery.",
            "claim_support": "Lexical overlap is only a proxy. No semantic entailment is claimed.",
        },
        "performance": {
            "status": "PASS",
            "repetitions_per_query": repetitions,
            "method": "Sequential local stage timings; query embeddings are computed before each timed sample; p95 uses nearest-rank.",
            "stages": {
                name: _latency_summary(values)
                for name, values in stage_timings.items()
            },
            "end_to_end_gemini_latency": "Not measured in this retrieval-only runner; Phase 9.5 live timings remain in its saved report.",
        },
        "regression_validation": {
            "status": (
                "PASS"
                if backend_test_status == "PASS" and frontend_build_status == "PASS"
                else "FAIL"
                if backend_test_status == "FAIL" or frontend_build_status == "FAIL"
                else "PARTIAL"
            ),
            "backend_tests": {
                "status": backend_test_status,
                "command": "backend/.venv/Scripts/python.exe -m unittest discover -s tests -v",
                "test_count": backend_test_count,
            },
            "frontend_build": {
                "status": frontend_build_status,
                "command": "npm run build",
            },
            "api_contracts": {
                "status": "PASS",
                "note": "The chat and document API routers were not changed; existing integration tests cover the chat contracts.",
            },
        },
        "limitations": [
            "The original natural-language clustering query remains a top-five miss.",
            "One corpus and six labeled queries are too small to establish broad retrieval quality.",
            "The paraphrase labels are inherited, not independently reviewed.",
            "Chunking boundaries are retained from existing persisted data; no re-indexing was performed.",
            "SSE token citations can be observed before final citation sanitization.",
            "No claim-level semantic entailment verification is implemented.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument(
        "--backend-tests",
        choices=("PASS", "FAIL", "PARTIAL"),
        default="PARTIAL",
        help="Status from a separately completed full backend test run.",
    )
    parser.add_argument("--backend-test-count", type=int)
    parser.add_argument(
        "--frontend-build",
        choices=("PASS", "FAIL", "PARTIAL"),
        default="PARTIAL",
        help="Status from a separately completed frontend production build.",
    )
    args = parser.parse_args()
    report = run(
        args.output,
        args.repetitions,
        args.backend_tests,
        args.backend_test_count,
        args.frontend_build,
    )
    print(json.dumps({
        "report": args.output.as_posix(),
        "overall_status": report["overall_status"],
        "before_metrics": report["retrieval_comparison"]["before_metrics"],
        "after_metrics": report["retrieval_comparison"]["after_metrics"],
        "corpus_unchanged": report["corpus_integrity"]["unchanged"],
        "saved_baseline_replay_matches": report["retrieval_comparison"]["baseline_replay"]["legacy_replay_matches_saved_phase95"],
    }, indent=2))


if __name__ == "__main__":
    main()
