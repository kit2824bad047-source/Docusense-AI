"""RAG chat, streaming, health, and conversation management endpoints."""

import json
import re
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.schemas.chat import (
    ChatAskResponse,
    ChatHealthResponse,
    ChatQuestion,
    ConversationResponse,
    ConversationSummary,
    CreateConversationRequest,
)
from app.services.chroma_service import ChromaService
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.api.dependencies import get_current_user

router = APIRouter(prefix="/chat", tags=["Chat"])

_CITATION_MARKER = re.compile(r"^\s*S\d+(?:\s*,\s*S\d+)*\s*$", re.IGNORECASE)
_CITATION_PREFIX = re.compile(r"^\[\s*S?\d*(?:\s*,\s*S?\d*)*\s*$", re.IGNORECASE)
_CITATION_LIKE = re.compile(r"^\s*S\d+", re.IGNORECASE)


class CitationMarkerFilter:
    def __init__(self) -> None:
        self.pending = ""

    def feed(self, text: str) -> str:
        combined = self.pending + text
        self.pending = ""
        visible: list[str] = []
        cursor = 0
        while cursor < len(combined):
            opening = combined.find("[", cursor)
            if opening < 0:
                visible.append(combined[cursor:])
                break
            visible.append(combined[cursor:opening])
            closing = combined.find("]", opening + 1)
            if closing < 0:
                marker_candidate = combined[opening:]
                if _CITATION_PREFIX.fullmatch(marker_candidate):
                    self.pending = marker_candidate
                    break
                visible.append("[")
                cursor = opening + 1
                continue
            body = combined[opening + 1:closing]
            if _CITATION_MARKER.fullmatch(body) or _CITATION_LIKE.match(body):
                cursor = closing + 1
                continue
            visible.append("[")
            cursor = opening + 1
        return "".join(visible)

    def finish(self) -> str:
        self.pending = ""
        return ""


def get_rag_service(settings: Settings = Depends(get_settings)) -> RAGService:
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    embeddings = EmbeddingService(settings.UPLOAD_DIR)
    return RAGService(settings, chroma, embeddings)


def _event(name: str, payload: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/health", response_model=ChatHealthResponse)
def chat_health(settings: Settings = Depends(get_settings)) -> ChatHealthResponse:
    provider_status = LLMService(settings).health()
    try:
        ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR).collection_stats()
        retrieval_available = True
    except HTTPException:
        retrieval_available = False
    return ChatHealthResponse(**provider_status, retrieval_available=retrieval_available)


@router.post("/ask", response_model=ChatAskResponse)
def ask_question(
    request: ChatQuestion,
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ChatAskResponse:
    prepared = rag.prepare_turn(request, owner_id=user["id"])
    return ChatAskResponse(**rag.generate_answer(prepared))


@router.post("/stream")
def stream_answer(
    request: ChatQuestion,
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> StreamingResponse:
    prepared = rag.prepare_turn(request, owner_id=user["id"])

    def generate() -> Iterator[str]:
        yield _event("meta", {
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": len(prepared["sources"]),
            "model_name": prepared["model_name"],
            "citation_status": "pending",
        })
        raw_answer_parts = []
        citation_filter = CitationMarkerFilter()

        def emit_provisional_text(text: str) -> Iterator[str]:
            raw_answer_parts.append(text)
            visible_text = citation_filter.feed(text)
            if visible_text:
                yield _event("token", {
                    "text": visible_text,
                    "provisional": True,
                    "citations_verified": False,
                })

        try:
            if prepared["has_context"]:
                for part in rag.llm.stream(prepared["prompt"]):
                    yield from emit_provisional_text(part)
            else:
                yield from emit_provisional_text(
                    "I couldn't find that information in the uploaded documents."
                )

            citation_filter.finish()
            result = rag.finish_stream(prepared, "".join(raw_answer_parts))
            yield _event("done", result)
        except HTTPException as exc:
            yield _event("error", {"detail": exc.detail, "status_code": exc.status_code})
        except Exception:
            yield _event("error", {"detail": "Chat response could not be completed.", "status_code": 502})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/conversations", response_model=ConversationResponse, status_code=201)
def create_conversation(
    request: CreateConversationRequest,
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ConversationResponse:
    if request.document_id:
        rag.chroma.get_metadata(request.document_id, user["id"])
    conversation = rag.conversations.create(request.title, request.document_id, owner_id=user["id"])
    conversation["message_count"] = 0
    return ConversationResponse(**conversation)


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> list[ConversationSummary]:
    return [ConversationSummary(**item) for item in rag.conversations.list(owner_id=user["id"])]


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ConversationResponse:
    conversation = rag.conversations.get(conversation_id, owner_id=user["id"])
    conversation["message_count"] = len(conversation.get("messages", []))
    return ConversationResponse(**conversation)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    rag: RAGService = Depends(get_rag_service),
    user: dict[str, str] = Depends(get_current_user),
) -> None:
    rag.conversations.delete(conversation_id, owner_id=user["id"])
