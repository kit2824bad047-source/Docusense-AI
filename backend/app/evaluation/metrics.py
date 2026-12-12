"""Deterministic metrics for labelled RAG evaluation runs."""

import re
from typing import Any


TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
CITATION_PATTERN = re.compile(r"\[(S\d+)\]")
NO_CONTEXT_PATTERN = re.compile(
    r"\b(?:could(?:n't| not) find|not found|does not contain|doesn't contain|"
    r"not present|not mentioned|no information|unable to find|cannot find)\b",
    re.IGNORECASE,
)


def evaluate_run(dataset: dict[str, Any], predictions: dict[str, Any], k: int = 5) -> dict[str, Any]:
    if k < 1:
        raise ValueError("K must be at least 1.")
    cases = dataset.get("cases")
    prediction_cases = predictions.get("cases")
    if not isinstance(cases, list) or not isinstance(prediction_cases, list):
        raise ValueError("Dataset and predictions must each contain a cases list.")

    prediction_by_id = {
        str(item["case_id"]): item
        for item in prediction_cases
        if isinstance(item, dict) and item.get("case_id")
    }
    missing = [str(case["case_id"]) for case in cases if str(case.get("case_id")) not in prediction_by_id]
    if missing:
        raise ValueError(f"Predictions are missing cases: {', '.join(missing)}")

    precision_values = []
    recall_values = []
    reciprocal_ranks = []
    duplicates = 0
    retrieved_count = 0
    relevance_values = []
    groundedness_values = []
    citation_valid = 0
    citation_count = 0
    citation_covered_answers = 0
    supported_answer_count = 0
    no_context_correct = []
    retrieval_success_values = []
    per_query_metrics = []

    for case in cases:
        prediction = prediction_by_id[str(case["case_id"])]
        retrieved = [str(item) for item in prediction.get("retrieved_chunk_ids", [])]
        unique_retrieved = set(retrieved)
        duplicates += len(retrieved) - len(unique_retrieved)
        retrieved_count += len(retrieved)
        relevant = set(str(item) for item in case.get("relevant_chunk_ids", []))

        if relevant:
            top = retrieved[:k]
            hits = len(set(top) & relevant)
            precision_values.append(hits / k)
            recall_values.append(hits / len(relevant))
            reciprocal_rank = next(
                (1 / rank for rank, chunk_id in enumerate(retrieved, 1) if chunk_id in relevant),
                0.0,
            )
            reciprocal_ranks.append(reciprocal_rank)
            retrieval_success = bool(set(retrieved) & relevant)
            retrieval_success_values.append(retrieval_success)
        else:
            top = retrieved[:k]
            hits = 0
            reciprocal_rank = None
            retrieval_success = None

        per_query_metrics.append({
            "case_id": str(case["case_id"]),
            "query": str(case.get("question", "")),
            "expected_relevant_chunk_ids": sorted(relevant),
            "retrieved_chunk_ids": retrieved,
            "relevant_retrieved_chunk_ids": [
                chunk_id for chunk_id in retrieved if chunk_id in relevant
            ],
            "irrelevant_retrieved_chunk_ids": [
                chunk_id for chunk_id in retrieved if chunk_id not in relevant
            ],
            "retrieval_ranking": [
                {
                    "rank": rank,
                    "chunk_id": chunk_id,
                    "relevant": chunk_id in relevant,
                }
                for rank, chunk_id in enumerate(retrieved, 1)
            ],
            "precision_at_k": hits / k if relevant else None,
            "recall_at_k": hits / len(relevant) if relevant else None,
            "reciprocal_rank": reciprocal_rank,
            "duplicate_retrieval_rate": (
                (len(retrieved) - len(unique_retrieved)) / len(retrieved)
                if retrieved else None
            ),
            "retrieval_success": retrieval_success,
        })

        answer = str(prediction.get("answer", "")).strip()
        answer_tokens = _content_tokens(answer)
        reference_tokens = _content_tokens(str(case.get("reference_answer", "")))
        if reference_tokens:
            relevance_values.append(_token_f1(answer_tokens, reference_tokens))

        source_text = " ".join(
            str(source.get("relevant_text", ""))
            for source in prediction.get("sources", [])
            if isinstance(source, dict)
        )
        evidence_tokens = _content_tokens(source_text)
        is_abstention = _is_abstention(answer)
        if answer_tokens and not is_abstention:
            groundedness_values.append(len(answer_tokens & evidence_tokens) / len(answer_tokens))

        source_map = {
            str(source.get("source_id")): str(source.get("chunk_id"))
            for source in prediction.get("sources", [])
            if isinstance(source, dict) and source.get("source_id") and source.get("chunk_id")
        }
        cited_ids = [
            str(source_id)
            for source_id in prediction.get(
                "attempted_citations",
                CITATION_PATTERN.findall(answer),
            )
        ]
        citation_count += len(cited_ids)
        citation_valid += sum(
            1 for source_id in cited_ids
            if source_id in source_map and source_map[source_id] in unique_retrieved
        )
        if not case.get("unanswerable"):
            supported_answer_count += 1
            if any(
                source_id in source_map and source_map[source_id] in unique_retrieved
                for source_id in cited_ids
            ):
                citation_covered_answers += 1

        if case.get("unanswerable"):
            no_context_correct.append(
                is_abstention and not cited_ids
            )

    return {
        "k": k,
        "methods": {
            "precision_at_k": "Relevant unique chunk IDs in the first K results divided by K, averaged over answerable cases.",
            "recall_at_k": "Relevant unique chunk IDs in the first K results divided by the labelled relevant IDs, averaged over answerable cases.",
            "mean_reciprocal_rank": "Mean reciprocal rank of the first labelled relevant chunk over answerable cases; a miss contributes zero.",
            "duplicate_retrieval_rate": "Repeated chunk IDs divided by all returned chunk IDs.",
            "retrieval_success_rate": "Answerable queries with at least one labelled relevant chunk retrieved divided by answerable queries.",
            "answer_relevance": "Mean token-level F1 between generated and reference answers after removing citation markers and common stop words.",
            "groundedness": "Mean fraction of non-stopword factual-answer tokens found in retrieved source text; refusal/abstention answers are excluded. This is a lexical proxy, not entailment verification.",
            "citation_validity": "Citations whose source ID maps to a retrieved chunk divided by all citation markers.",
            "citation_coverage": "Answerable cases with at least one valid mapped citation divided by answerable cases.",
            "no_context_fallback_accuracy": "Unanswerable cases whose final answer explicitly abstains according to the known no-context phrase matcher and contains no citations, divided by unanswerable cases.",
        },
        "metrics": {
            "precision_at_k": _mean_metric(precision_values),
            "recall_at_k": _mean_metric(recall_values),
            "mean_reciprocal_rank": _mean_metric(reciprocal_ranks),
            "retrieval_success_rate": _mean_metric(retrieval_success_values),
            "duplicate_retrieval_rate": {
                "value": duplicates / retrieved_count if retrieved_count else None,
                "numerator": duplicates,
                "denominator": retrieved_count,
            },
            "answer_relevance": _mean_metric(relevance_values),
            "groundedness": _mean_metric(groundedness_values),
            "citation_validity": {
                "value": citation_valid / citation_count if citation_count else None,
                "numerator": citation_valid,
                "denominator": citation_count,
            },
            "citation_coverage": {
                "value": citation_covered_answers / supported_answer_count if supported_answer_count else None,
                "numerator": citation_covered_answers,
                "denominator": supported_answer_count,
            },
            "no_context_fallback_accuracy": _mean_metric(no_context_correct),
        },
        "case_count": len(cases),
        "per_query_metrics": per_query_metrics,
    }


def _content_tokens(text: str) -> set[str]:
    return {
        token for token in TOKEN_PATTERN.findall(CITATION_PATTERN.sub("", text).casefold())
        if token not in {
            "a", "an", "and", "are", "as", "be", "before", "by", "for", "from",
            "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
            "was", "were", "what", "with",
        }
    }


def _is_abstention(answer: str) -> bool:
    return bool(NO_CONTEXT_PATTERN.search(answer))


def _token_f1(answer_tokens: set[str], reference_tokens: set[str]) -> float:
    if not answer_tokens or not reference_tokens:
        return 0.0
    overlap = len(answer_tokens & reference_tokens)
    precision = overlap / len(answer_tokens)
    recall = overlap / len(reference_tokens)
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _mean_metric(values: list[float | bool]) -> dict[str, Any]:
    return {
        "value": sum(values) / len(values) if values else None,
        "numerator": sum(values) if values else 0,
        "denominator": len(values),
    }
