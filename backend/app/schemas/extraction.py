"""Pydantic schemas for document text extraction."""

from typing import List, Optional

from pydantic import BaseModel


class ExtractedPage(BaseModel):
    page: int
    text: str


class ExtractionStatus(BaseModel):
    document_id: str
    filename: str
    file_type: str
    extraction_status: str
    character_count: int
    page_count: Optional[int] = None
    error_message: Optional[str] = None
    extracted_at: Optional[str] = None


class ExtractionContent(ExtractionStatus):
    extracted_text: str
    pages: List[ExtractedPage]
