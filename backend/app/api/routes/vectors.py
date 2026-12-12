"""ChromaDB vector indexing and semantic search routes."""

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.vector import (
    CollectionStats,
    VectorIndexResponse,
    VectorIndexStatus,
    VectorSearchRequest,
    VectorSearchResponse,
)
from app.services.chroma_service import ChromaService
from app.services.embedding_service import EmbeddingService
from app.api.dependencies import get_current_user
from app.services.document_service import DocumentService

router = APIRouter(prefix="/vectors", tags=["Vectors"])


def get_chroma_service(settings: Settings = Depends(get_settings)) -> ChromaService:
    return ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)


def get_embedding_service(settings: Settings = Depends(get_settings)) -> EmbeddingService:
    return EmbeddingService(settings.UPLOAD_DIR)


def get_document_service(settings: Settings = Depends(get_settings)) -> DocumentService:
    return DocumentService(settings.UPLOAD_DIR)


@router.post("/index/{document_id}", response_model=VectorIndexResponse)
def index_document(
    document_id: str,
    batch_size: int = 32,
    service: ChromaService = Depends(get_chroma_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> VectorIndexResponse:
    service.get_metadata(document_id, user["id"])
    result = service.index_document(document_id, batch_size)
    document_service.set_processing_status(document_id, "indexed", user["id"])
    return VectorIndexResponse(**result)


@router.get("/index-status/{document_id}", response_model=VectorIndexStatus)
def get_index_status(
    document_id: str,
    service: ChromaService = Depends(get_chroma_service),
    user: dict[str, str] = Depends(get_current_user),
) -> VectorIndexStatus:
    service.get_metadata(document_id, user["id"])
    return VectorIndexStatus(**service.get_index_status(document_id))


@router.post("/search", response_model=VectorSearchResponse)
def semantic_search(
    request: VectorSearchRequest,
    chroma: ChromaService = Depends(get_chroma_service),
    embedding: EmbeddingService = Depends(get_embedding_service),
    user: dict[str, str] = Depends(get_current_user),
) -> VectorSearchResponse:
    if request.document_id:
        chroma.get_metadata(request.document_id, user["id"])
    generated = embedding.generate_individual(
        {"chunk_id": "query", "chunk_index": 0, "text": request.query},
        "query",
    )
    return VectorSearchResponse(**chroma.search(
        generated["vector"],
        request.query,
        request.document_id,
        request.top_k,
        owner_id=user["id"],
    ))


@router.get("/collection-stats", response_model=CollectionStats)
def get_collection_stats(
    service: ChromaService = Depends(get_chroma_service),
    user: dict[str, str] = Depends(get_current_user),
) -> CollectionStats:
    return CollectionStats(**service.collection_stats(owner_id=user["id"]))


@router.delete("/index/{document_id}", status_code=204)
def delete_vector_index(
    document_id: str,
    service: ChromaService = Depends(get_chroma_service),
    user: dict[str, str] = Depends(get_current_user),
) -> None:
    service.get_metadata(document_id, user["id"])
    service.delete_index(document_id)
