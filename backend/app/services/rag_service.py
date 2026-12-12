"""RAG orchestration: retrieve, assemble bounded context, answer, and cite sources."""

import re
import time
from typing import Any

from fastapi import HTTPException, status

from app.core.config import Settings
from app.services.chroma_service import ChromaService
from app.services.conversation_store import ConversationStore
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.prompt_service import build_user_prompt
from app.services.retrieval_service import RetrievalService


NO_CONTEXT_ANSWER = "I couldn't find that information in the uploaded documents."
CITATION_PATTERN = re.compile(r"\[(S\d+)\]")
MALFORMED_CITATION_PATTERN = re.compile(r"\[\s*S\d+\s*,\s*S\d+(?:\s*,\s*S\d+)*\s*\]")
WORD_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
MULTI_DOCUMENT_PATTERN = re.compile(
    r"\b(compare|comparison|contrast|difference|differences|conflict|conflicting|disagree|disagreement|across|between|both|common findings|each (?:document|file)|multiple documents|documents|which document)\b",
    re.IGNORECASE,
)


class RAGService:
    def __init__(
        self,
        settings: Settings,
        chroma: ChromaService,
        embeddings: EmbeddingService,
    ) -> None:
        self.settings = settings
        self.chroma = chroma
        self.embeddings = embeddings
        self.retrieval = RetrievalService(
            chroma,
            semantic_weight=settings.RAG_SEMANTIC_WEIGHT,
            keyword_weight=settings.RAG_KEYWORD_WEIGHT,
            candidate_multiplier=settings.RAG_RETRIEVAL_CANDIDATE_MULTIPLIER,
            rerank_enabled=settings.RAG_RERANK_ENABLED,
        )
        self.llm = LLMService(settings)
        self.conversations = ConversationStore(settings.UPLOAD_DIR)

    def prepare_turn(self, request: Any, owner_id: str | None = None) -> dict[str, Any]:
        question = str(request.question).strip()
        if not question:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Question cannot be empty.")

        conversation = None
        if request.conversation_id:
            conversation = self.conversations.get(request.conversation_id, owner_id)
        document_id = request.document_id
        if document_id:
            self.chroma.get_metadata(document_id, owner_id)

        history = conversation.get("messages", [])[-8:] if conversation else []

        query_embedding = self.embeddings.generate_individual(
            {"chunk_id": "rag-query", "chunk_index": 0, "text": question},
            "rag-query",
        )
        top_k = min(max(int(request.top_k or self.settings.RAG_DEFAULT_TOP_K), 1), 20)
        max_context_chars = min(max(int(request.max_context_chars or self.settings.RAG_MAX_CONTEXT_CHARS), 500), 30000)
        requested_distance = request.max_cosine_distance
        max_distance = min(max(float(requested_distance if requested_distance is not None else self.settings.RAG_MAX_COSINE_DISTANCE), 0.0), 2.0)
        diversify_documents = not document_id and bool(MULTI_DOCUMENT_PATTERN.search(question))
        retrieval = self.retrieval.search(
            query_embedding["vector"],
            question,
            document_id,
            top_k,
            diversify_documents=diversify_documents,
            max_cosine_distance=max_distance,
            owner_id=owner_id,
        )

        sources = self._assemble_sources(
            retrieval["matches"],
            max_context_chars,
            diversify_documents,
        )
        prompt = build_user_prompt(question, sources, history)
        if conversation is None:
            conversation = self.conversations.create(title=question, document_id=document_id, owner_id=owner_id)
        self.conversations.append_user_message(conversation["conversation_id"], question, owner_id)
        return {
            "question": question,
            "conversation_id": conversation["conversation_id"],
            "document_id": document_id,
            "sources": sources,
            "prompt": prompt,
            "has_context": bool(sources),
            "model_name": self.settings.GEMINI_MODEL,
            "started_at": time.perf_counter(),
            "owner_id": owner_id,
        }

    def generate_answer(self, prepared: dict[str, Any]) -> dict[str, Any]:
        if prepared["has_context"]:
            raw_answer = self.llm.generate(prepared["prompt"])
            citation_audit = self.audit_citations(raw_answer, prepared["sources"])
            answer = self.validate_citations(raw_answer, prepared["sources"])
        else:
            answer = NO_CONTEXT_ANSWER
            citation_audit = [{"status": "no_context_fallback", "claim": answer, "source_ids": []}]
        self.conversations.append_assistant_message(
            prepared["conversation_id"],
            answer,
            prepared["sources"],
            prepared["model_name"],
            citation_audit,
            prepared["owner_id"],
        )
        return {
            "answer": answer,
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": len(prepared["sources"]),
            "model_name": prepared["model_name"],
            "processing_ms": int((time.perf_counter() - prepared["started_at"]) * 1000),
            "citation_audit": citation_audit,
            "citation_verification": self.citation_verification(
                answer,
                prepared["sources"],
            ),
        }

    def finish_stream(self, prepared: dict[str, Any], streamed_answer: str) -> dict[str, Any]:
        if prepared["has_context"]:
            citation_audit = self.audit_citations(streamed_answer, prepared["sources"])
            answer = self.validate_citations(streamed_answer, prepared["sources"])
        else:
            answer = NO_CONTEXT_ANSWER
            citation_audit = [{"status": "no_context_fallback", "claim": answer, "source_ids": []}]
        self.conversations.append_assistant_message(
            prepared["conversation_id"],
            answer,
            prepared["sources"],
            prepared["model_name"],
            citation_audit,
            prepared["owner_id"],
        )
        return {
            "answer": answer,
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": len(prepared["sources"]),
            "model_name": prepared["model_name"],
            "processing_ms": int((time.perf_counter() - prepared["started_at"]) * 1000),
            "citation_audit": citation_audit,
            "citation_verification": self.citation_verification(
                answer,
                prepared["sources"],
            ),
        }

    @staticmethod
    def citation_verification(
        answer: str,
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        source_map = {
            str(source.get("source_id")): source
            for source in sources
            if source.get("source_id")
        }
        cited_ids = list(dict.fromkeys(CITATION_PATTERN.findall(answer)))
        citations = []
        invalid_ids = []
        for source_id in cited_ids:
            source = source_map.get(source_id)
            if not source or not all(
                source.get(field)
                for field in ("document_id", "filename", "chunk_id")
            ):
                invalid_ids.append(source_id)
                continue
            citation = {
                "source_id": source_id,
                "document_id": str(source["document_id"]),
                "filename": str(source["filename"]),
                "chunk_id": str(source["chunk_id"]),
            }
            pages = [int(page) for page in source.get("page_references", [])]
            if pages:
                citation["page_references"] = pages
            citations.append(citation)
        status_value = (
            "validated_source_mapping"
            if cited_ids and not invalid_ids and len(citations) == len(cited_ids)
            else "invalid_source_mapping"
            if invalid_ids
            else "no_citations"
        )
        return {
            "status": status_value,
            "verified_citations": citations,
            "invalid_source_ids": invalid_ids,
            "claim_support_method": "lexical_overlap_proxy",
            "semantic_entailment_verified": False,
        }

    @staticmethod
    def audit_citations(answer: str, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        source_map = {
            str(source.get("source_id")): source
            for source in sources
            if source.get("source_id") and source.get("chunk_id") and source.get("document_id")
        }
        audit = []
        claim_parts = re.split(r"(?<=[.!?])\s+|\n+", answer.strip())
        claims = []
        for claim_part in claim_parts:
            if (
                claims
                and CITATION_PATTERN.search(claim_part)
                and not WORD_PATTERN.search(CITATION_PATTERN.sub("", claim_part))
            ):
                claims[-1] = f"{claims[-1]} {claim_part}".strip()
            else:
                claims.append(claim_part)

        for claim in claims:
            claim = claim.strip()
            if not claim:
                continue
            source_ids = CITATION_PATTERN.findall(claim)
            content = CITATION_PATTERN.sub("", claim).strip(" \t-*#")
            if not WORD_PATTERN.search(content):
                continue
            if MALFORMED_CITATION_PATTERN.search(claim):
                audit.append({
                    "status": "invalid_citation_format",
                    "claim": content,
                    "source_ids": [],
                })
                continue
            if not source_ids:
                status_value = (
                    "abstention"
                    if re.search(r"\b(not found|could(?:n't| not) find|no information)\b", content, re.IGNORECASE)
                    else "uncited_claim"
                )
                audit.append({"status": status_value, "claim": content, "source_ids": []})
                continue

            valid_sources = [source_map[source_id] for source_id in source_ids if source_id in source_map]
            invalid_ids = [source_id for source_id in source_ids if source_id not in source_map]
            if invalid_ids:
                audit.append({
                    "status": "invalid_source_id",
                    "claim": content,
                    "source_ids": invalid_ids,
                })
            if not valid_sources:
                continue

            claim_tokens = {
                token.casefold()
                for token in WORD_PATTERN.findall(content)
                if token.casefold() not in {
                    "a", "an", "and", "are", "as", "at", "be", "been", "being",
                    "by", "for", "from", "has", "have", "in", "is", "it", "of",
                    "on", "or", "that", "the", "this", "to", "was", "were", "with",
                }
            }
            evidence_tokens = {
                token.casefold()
                for source in valid_sources
                for token in WORD_PATTERN.findall(str(source.get("relevant_text", "")))
            }
            overlap = claim_tokens & evidence_tokens
            lexical_coverage = len(overlap) / len(claim_tokens) if claim_tokens else 1.0
            status_value = (
                "lexically_supported"
                if len(overlap) >= min(2, len(claim_tokens)) and lexical_coverage >= 0.2
                else "unsupported_by_lexical_proxy"
            )
            audit.append({
                "status": status_value,
                "claim": content,
                "source_ids": source_ids,
                "sources": [
                    {
                        "source_id": str(source["source_id"]),
                        "document_id": str(source["document_id"]),
                        "chunk_id": str(source["chunk_id"]),
                        "page_references": [int(page) for page in source.get("page_references", [])],
                    }
                    for source in valid_sources
                ],
                "lexical_coverage": lexical_coverage,
            })
        return audit

    @staticmethod
    def validate_citations(answer: str, sources: list[dict[str, Any]]) -> str:
        source_map = {
            str(source.get("source_id")): source
            for source in sources
            if source.get("source_id") and source.get("chunk_id") and source.get("document_id")
        }
        if not source_map:
            return NO_CONTEXT_ANSWER

        cited_ids = CITATION_PATTERN.findall(answer)
        if not cited_ids:
            normalized_answer = answer.casefold()
            if any(
                phrase in normalized_answer
                for phrase in ("not found in the uploaded documents", "couldn't find", "could not find")
            ):
                return answer.strip()
            return NO_CONTEXT_ANSWER

        answer = MALFORMED_CITATION_PATTERN.sub("", answer)
        answer = re.sub(r"\s+([.!?,;:])", r"\1", answer)
        validated = CITATION_PATTERN.sub(
            lambda match: match.group(0) if match.group(1) in source_map else "",
            answer,
        ).strip()
        if not CITATION_PATTERN.search(validated):
            return NO_CONTEXT_ANSWER
        return validated

    @staticmethod
    def _assemble_sources(
        matches: list[dict[str, Any]],
        max_context_chars: int,
        diversify_documents: bool = True,
    ) -> list[dict[str, Any]]:
        sources = []
        remaining = max_context_chars
        seen_chunks = set()
        seen_text_by_document: set[tuple[str, str]] = set()
        ordered_matches = list(matches)
        if diversify_documents:
            ordered_matches = []
            seen_documents = set()
            for match in matches:
                document_id = str(match.get("document_id", ""))
                if document_id and document_id not in seen_documents:
                    ordered_matches.append(match)
                    seen_documents.add(document_id)
            selected = {str(match.get("chunk_id", "")) for match in ordered_matches}
            ordered_matches.extend(
                match for match in matches
                if str(match.get("chunk_id", "")) not in selected
            )

        for match in ordered_matches:
            if remaining <= 0:
                break
            text = str(match.get("chunk_text", "")).strip()
            chunk_id = str(match.get("chunk_id", ""))
            document_id = str(match.get("document_id", ""))
            if not text or not chunk_id or not document_id:
                continue
            if chunk_id in seen_chunks:
                continue
            normalized_text = re.sub(r"\s+", " ", text).strip().casefold()
            text_key = (document_id, normalized_text)
            if text_key in seen_text_by_document:
                continue
            relevant_text = RAGService._fit_context_text(text, remaining)
            if not relevant_text:
                continue
            seen_chunks.add(chunk_id)
            seen_text_by_document.add(text_key)
            source_id = f"S{len(sources) + 1}"
            sources.append({
                "source_id": source_id,
                "document_id": document_id,
                "filename": str(match.get("filename", "")),
                "chunk_id": chunk_id,
                "chunk_index": int(match["chunk_index"]),
                "page_references": [int(page) for page in match.get("source_pages", [])],
                "relevant_text": relevant_text,
                "section_title": str(match.get("section_title") or ""),
                "cosine_distance": (
                    float(match["cosine_distance"])
                    if match.get("cosine_distance") is not None else None
                ),
                "similarity": (
                    float(match["similarity"])
                    if match.get("similarity") is not None else None
                ),
                "relevance_score": (
                    float(match["relevance_score"])
                    if match.get("relevance_score") is not None else None
                ),
            })
            remaining -= len(relevant_text)
        return sources

    @staticmethod
    def _fit_context_text(text: str, remaining: int) -> str:
        if len(text) <= remaining:
            return text
        candidate = text[:remaining]
        sentence_end = max(candidate.rfind(". "), candidate.rfind("! "), candidate.rfind("? "))
        if sentence_end >= remaining // 2:
            return candidate[:sentence_end + 1].rstrip()
        paragraph_end = candidate.rfind("\n")
        if paragraph_end >= remaining // 2:
            return candidate[:paragraph_end].rstrip()
        return candidate.rstrip()
