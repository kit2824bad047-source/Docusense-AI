"""Hybrid lexical/vector retrieval and lightweight local reranking."""

import logging
import re
from typing import Any

from app.services.chroma_service import ChromaService


logger = logging.getLogger(__name__)
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)


class RetrievalService:
    def __init__(
        self,
        chroma: ChromaService,
        semantic_weight: float = 0.65,
        keyword_weight: float = 0.35,
        candidate_multiplier: int = 4,
        rerank_enabled: bool = True,
    ) -> None:
        self.chroma = chroma
        self.semantic_weight = max(0.0, semantic_weight)
        self.keyword_weight = max(0.0, keyword_weight)
        self.candidate_multiplier = max(1, candidate_multiplier)
        self.rerank_enabled = rerank_enabled

    def search(
        self,
        query_vector: list[float],
        query: str,
        document_id: str | None,
        top_k: int,
        diversify_documents: bool = False,
        max_cosine_distance: float | None = None,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        candidate_k = min(max(top_k * self.candidate_multiplier, top_k), 100)
        if owner_id is None:
            semantic = self.chroma.search(query_vector, query, document_id, candidate_k)
            keyword = self.chroma.keyword_search(query, document_id, candidate_k)
        else:
            semantic = self.chroma.search(query_vector, query, document_id, candidate_k, owner_id=owner_id)
            keyword = self.chroma.keyword_search(query, document_id, candidate_k, owner_id=owner_id)
        matches = self.fuse_candidates(
            semantic["matches"],
            keyword["matches"],
            self.semantic_weight,
            self.keyword_weight,
            max_cosine_distance,
        )
        adjacent_matches = (
            self.chroma.adjacent_chunks(matches[:20], owner_id=owner_id)
            if owner_id is not None
            else self.chroma.adjacent_chunks(matches[:20])
        )
        matches = self.add_adjacent_candidates(matches, adjacent_matches)

        if self.rerank_enabled and matches:
            try:
                matches = self._rerank(query, matches)
            except Exception:
                logger.exception("Local RAG reranking failed; retaining hybrid-ranked candidates.")

        if diversify_documents:
            selected = []
            seen_documents = set()
            for match in matches:
                match_document_id = str(match.get("document_id", ""))
                if match_document_id and match_document_id not in seen_documents:
                    selected.append(match)
                    seen_documents.add(match_document_id)
                    if len(selected) == top_k:
                        break
            selected_ids = {str(match["chunk_id"]) for match in selected}
            selected.extend(
                match for match in matches
                if str(match["chunk_id"]) not in selected_ids
            )
            selected = selected[:top_k]
        else:
            selected = matches[:top_k]
        return {
            "query": query,
            "document_id": document_id,
            "top_k": top_k,
            "result_count": len(selected),
            "matches": selected,
        }

    @staticmethod
    def add_adjacent_candidates(
        matches: list[dict[str, Any]],
        adjacent_matches: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        candidates_by_id = {str(match["chunk_id"]): match for match in matches}
        for adjacent in adjacent_matches:
            seed = candidates_by_id[str(adjacent["adjacent_to_chunk_id"])]
            adjacency_score = float(seed["hybrid_score"]) * 0.9
            chunk_id = str(adjacent["chunk_id"])
            existing = candidates_by_id.get(chunk_id)
            if existing is not None:
                if adjacency_score > float(existing["hybrid_score"]):
                    existing["hybrid_score"] = adjacency_score
                    existing["adjacency_score"] = adjacency_score
                continue

            adjacent.update({
                "semantic_score": None,
                "keyword_score": 0.0,
                "normalized_semantic_score": 0.0,
                "normalized_keyword_score": 0.0,
                "hybrid_score": adjacency_score,
                "adjacency_score": adjacency_score,
            })
            candidates_by_id[chunk_id] = adjacent
            matches.append(adjacent)
        return matches

    @classmethod
    def fuse_candidates(
        cls,
        semantic_matches: list[dict[str, Any]],
        keyword_matches: list[dict[str, Any]],
        semantic_weight: float,
        keyword_weight: float,
        max_cosine_distance: float | None = None,
    ) -> list[dict[str, Any]]:
        candidates: dict[str, dict[str, Any]] = {}
        for match in semantic_matches:
            candidates[str(match["chunk_id"])] = {
                **match,
                "semantic_score": float(match["similarity"]),
                "keyword_score": None,
            }

        for match in keyword_matches:
            chunk_id = str(match["chunk_id"])
            if chunk_id in candidates:
                candidates[chunk_id]["keyword_score"] = float(match["keyword_score"])
                if not candidates[chunk_id].get("section_title"):
                    candidates[chunk_id]["section_title"] = match.get("section_title", "")
            else:
                candidates[chunk_id] = {
                    **match,
                    "semantic_score": None,
                    "keyword_score": float(match["keyword_score"]),
                }

        matches = list(candidates.values())
        if max_cosine_distance is not None:
            matches = [
                match for match in matches
                if match.get("cosine_distance") is None
                or float(match["cosine_distance"]) <= max_cosine_distance
            ]
        semantic_normalized = cls._normalize({
            str(match["chunk_id"]): match.get("semantic_score")
            for match in matches
        })
        keyword_normalized = cls._normalize({
            str(match["chunk_id"]): match.get("keyword_score")
            for match in matches
        })
        weight_total = max(0.0, semantic_weight) + max(0.0, keyword_weight)
        normalized_semantic_weight = max(0.0, semantic_weight) / weight_total if weight_total else 0.5
        normalized_keyword_weight = max(0.0, keyword_weight) / weight_total if weight_total else 0.5

        for match in matches:
            chunk_id = str(match["chunk_id"])
            match["normalized_semantic_score"] = semantic_normalized.get(chunk_id, 0.0)
            match["normalized_keyword_score"] = keyword_normalized.get(chunk_id, 0.0)
            has_semantic_score = match.get("semantic_score") is not None
            has_keyword_score = float(match.get("keyword_score") or 0.0) > 0
            active_weight = (
                (normalized_semantic_weight if has_semantic_score else 0.0)
                + (normalized_keyword_weight if has_keyword_score else 0.0)
            )
            if active_weight:
                match["hybrid_score"] = (
                    normalized_semantic_weight * match["normalized_semantic_score"]
                    * has_semantic_score
                    + normalized_keyword_weight * match["normalized_keyword_score"]
                    * has_keyword_score
                ) / active_weight
            else:
                match["hybrid_score"] = 0.0
        return sorted(matches, key=lambda match: match["hybrid_score"], reverse=True)

    @staticmethod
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

    @classmethod
    def _rerank(cls, query: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        query_tokens = set(TOKEN_PATTERN.findall(query.casefold()))
        normalized_query = " ".join(TOKEN_PATTERN.findall(query.casefold()))
        for candidate in candidates:
            text = str(candidate.get("chunk_text", ""))
            text_tokens = set(TOKEN_PATTERN.findall(text.casefold()))
            coverage = len(query_tokens & text_tokens) / len(query_tokens) if query_tokens else 0.0
            phrase_match = bool(normalized_query and normalized_query in " ".join(TOKEN_PATTERN.findall(text.casefold())))
            title_tokens = set(TOKEN_PATTERN.findall(str(candidate.get("section_title", "")).casefold()))
            title_coverage = len(query_tokens & title_tokens) / len(query_tokens) if query_tokens else 0.0
            rerank_score = min(1.0, 0.8 * coverage + 0.15 * title_coverage + 0.25 * phrase_match)
            candidate["rerank_score"] = rerank_score
            candidate["relevance_score"] = 0.7 * float(candidate["hybrid_score"]) + 0.3 * rerank_score
        return sorted(candidates, key=lambda match: match["relevance_score"], reverse=True)
