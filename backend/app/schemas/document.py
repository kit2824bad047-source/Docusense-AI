"""Pydantic schemas for document operations."""

from datetime import datetime

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    """Safe document metadata returned by the API."""

    id: str
    name: str
    file_type: str
    size: int
    uploaded_at: datetime
    processing_status: str = "uploaded"


class DocumentListResponse(BaseModel):
    """Document collection response."""

    documents: list[DocumentResponse]
