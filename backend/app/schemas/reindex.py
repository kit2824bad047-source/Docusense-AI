"""Request and response models for explicit document re-indexing."""

from pydantic import BaseModel, Field


class ReindexRequest(BaseModel):
    confirm: bool = False
    chunk_size: int = Field(default=800, ge=1)
    chunk_overlap: int = Field(default=120, ge=0)


class ReindexResponse(BaseModel):
    document_id: str
    filename: str
    dry_run: bool
    current_vector_count: int
    proposed_chunk_count: int
    indexed_chunk_count: int | None = None
    reused_embedding_count: int | None = None
    message: str
