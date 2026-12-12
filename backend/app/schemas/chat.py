"""Request and response models for RAG chat and conversations."""

from typing import Any, List, Optional

from pydantic import BaseModel, Field, field_validator


class ChatQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=5000)
    document_id: Optional[str] = None
    conversation_id: Optional[str] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    max_context_chars: Optional[int] = Field(default=None, ge=500, le=30000)
    max_cosine_distance: Optional[float] = Field(default=None, ge=0.0, le=2.0)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Question cannot be empty.")
        return value.strip()


class ChatSource(BaseModel):
    source_id: str
    document_id: str
    filename: str
    chunk_id: str
    chunk_index: int
    page_references: List[int] = []
    relevant_text: str
    section_title: str = ""
    cosine_distance: Optional[float] = None
    similarity: Optional[float] = None
    relevance_score: Optional[float] = None


class ChatAskResponse(BaseModel):
    answer: str
    conversation_id: str
    sources: List[ChatSource]
    retrieved_chunk_count: int
    model_name: str
    processing_ms: int
    citation_audit: List[dict[str, Any]] = []
    citation_verification: dict[str, Any] = {}


class ChatMessage(BaseModel):
    message_id: str
    role: str
    content: str
    created_at: str
    sources: List[ChatSource] = []
    model_name: Optional[str] = None
    citation_audit: List[dict[str, Any]] = []


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    document_id: Optional[str] = None
    created_at: str
    updated_at: str
    message_count: int


class ConversationResponse(ConversationSummary):
    messages: List[ChatMessage] = []


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New conversation", max_length=120)
    document_id: Optional[str] = None


class ChatHealthResponse(BaseModel):
    provider: str
    model_name: str
    configured: bool
    status: str
    retrieval_available: bool
