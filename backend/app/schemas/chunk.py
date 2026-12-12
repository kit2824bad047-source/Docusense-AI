"""Pydantic schemas for document chunks."""

from typing import List, Optional

from pydantic import BaseModel


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    character_count: int
    filename: str
    source_pages: List[int] = []
    section_title: Optional[str] = None
    created_at: str
    chunking_config_version: str


class ChunkConfiguration(BaseModel):
    chunk_size: int
    chunk_overlap: int
    version: str


class ChunkStatus(BaseModel):
    document_id: str
    filename: str
    file_type: str = ""
    chunk_status: str
    chunk_count: int
    character_count: int
    configuration: Optional[ChunkConfiguration] = None
    error_message: Optional[str] = None
    created_at: Optional[str] = None


class ChunkListResponse(BaseModel):
    document_id: str
    filename: str
    file_type: str = ""
    chunk_status: str
    chunk_count: int
    character_count: int
    configuration: Optional[ChunkConfiguration] = None
    chunks: List[Chunk]
    error_message: Optional[str] = None

