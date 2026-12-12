"""Pydantic schemas for persisted document embeddings."""

from typing import List, Optional

from pydantic import BaseModel


class ChunkEmbedding(BaseModel):
    embedding_id: str
    document_id: str
    chunk_id: str
    chunk_index: int
    model_name: str
    model_revision: str
    vector_dimensions: int
    normalized: bool
    created_at: str
    vector: List[float]
    filename: str
    source_pages: List[int] = []
    character_count: int


class EmbeddingStatus(BaseModel):
    document_id: str
    filename: str
    embedding_status: str
    embedded_chunk_count: int
    reused_chunk_count: int = 0
    vector_dimensions: Optional[int] = None
    model_name: Optional[str] = None
    normalized: bool = False
    batch_size: Optional[int] = None
    processed_chunk_count: int = 0
    failed_chunk_count: int = 0
    error_message: Optional[str] = None
    created_at: Optional[str] = None


class EmbeddingListResponse(BaseModel):
    document_id: str
    filename: str
    embedding_status: str
    embedded_chunk_count: int
    reused_chunk_count: int = 0
    vector_dimensions: Optional[int] = None
    model_name: Optional[str] = None
    normalized: bool = False
    batch_size: Optional[int] = None
    processed_chunk_count: int = 0
    failed_chunk_count: int = 0
    embeddings: List[ChunkEmbedding]
    error_message: Optional[str] = None
    created_at: Optional[str] = None
