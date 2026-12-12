"""Pydantic schemas for ChromaDB vector indexing and search."""

from typing import List, Optional

from pydantic import BaseModel


class VectorSearchRequest(BaseModel):
    query: str
    document_id: Optional[str] = None
    top_k: int = 5


class VectorMatch(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    file_type: str
    chunk_index: int
    chunk_text: str
    source_pages: List[int] = []
    section_title: str = ""
    cosine_distance: float
    similarity: float


class VectorIndexStatus(BaseModel):
    document_id: str
    filename: str
    index_status: str
    indexed_chunk_count: int
    collection_name: str
    distance_metric: str
    error_message: Optional[str] = None
    indexed_at: Optional[str] = None


class VectorIndexResponse(VectorIndexStatus):
    vector_dimensions: int
    embedding_model: str
    batch_size: int


class VectorSearchResponse(BaseModel):
    query: str
    document_id: Optional[str] = None
    top_k: int
    result_count: int
    matches: List[VectorMatch]


class CollectionStats(BaseModel):
    collection_name: str
    distance_metric: str
    vector_count: int
    indexed_document_count: int
