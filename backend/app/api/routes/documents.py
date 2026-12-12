"""Document upload and library API routes."""

from fastapi import APIRouter, Depends, File, UploadFile, HTTPException

from app.core.config import Settings, get_settings
from app.schemas.document import DocumentListResponse, DocumentResponse
from app.schemas.reindex import ReindexRequest, ReindexResponse
from app.schemas.extraction import ExtractionContent, ExtractionStatus
from app.schemas.chunk import ChunkListResponse, ChunkStatus
from app.schemas.embedding import EmbeddingListResponse, EmbeddingStatus, ChunkEmbedding
from app.services.document_extractor import DocumentExtractor
from app.services.document_service import DocumentService
from app.services.chunking_service import ChunkingService, DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP
from app.services.embedding_service import EmbeddingService
from app.services.chroma_service import ChromaService
from app.services.reindex_service import ReindexService
from app.api.dependencies import get_current_user

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_document_service(settings: Settings = Depends(get_settings)) -> DocumentService:
    return DocumentService(settings.UPLOAD_DIR)


def get_document_extractor(settings: Settings = Depends(get_settings)) -> DocumentExtractor:
    return DocumentExtractor(settings.UPLOAD_DIR)


def get_chunking_service(settings: Settings = Depends(get_settings)) -> ChunkingService:
    return ChunkingService(settings.UPLOAD_DIR)


def get_embedding_service(settings: Settings = Depends(get_settings)) -> EmbeddingService:
    return EmbeddingService(settings.UPLOAD_DIR)


def get_chroma_service(settings: Settings = Depends(get_settings)) -> ChromaService:
    return ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)


def get_reindex_service(settings: Settings = Depends(get_settings)) -> ReindexService:
    return ReindexService(
        settings.UPLOAD_DIR,
        ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR),
        EmbeddingService(settings.UPLOAD_DIR),
    )


@router.post("/upload", response_model=DocumentResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> DocumentResponse:
    """Validate and securely store one PDF, DOCX or TXT document."""
    return DocumentResponse(**await service.upload(file, owner_id=user["id"]))


@router.post("/upload/multiple", response_model=DocumentListResponse, status_code=201)
async def upload_documents(
    files: list[UploadFile] = File(...),
    service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> DocumentListResponse:
    if not files:
        raise HTTPException(status_code=422, detail="At least one file is required.")
    if len(files) > 10:
        raise HTTPException(status_code=413, detail="Upload no more than 10 documents at once.")
    uploaded = []
    for file in files:
        try:
            uploaded.append(await service.upload(file, owner_id=user["id"]))
        except HTTPException as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"message": exc.detail, "filename": file.filename},
            ) from exc
    return DocumentListResponse(documents=[DocumentResponse(**item) for item in uploaded])


@router.get("", response_model=DocumentListResponse)
def list_documents(
    service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> DocumentListResponse:
    """List persisted document metadata."""
    return DocumentListResponse(documents=[DocumentResponse(**item) for item in service.list_documents(owner_id=user["id"])])


@router.post("/{document_id}/extract", response_model=ExtractionContent)
def extract_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
    extractor: DocumentExtractor = Depends(get_document_extractor),
    user: dict[str, str] = Depends(get_current_user),
) -> ExtractionContent:
    """Extract text and persist the structured result."""
    metadata = service.get_metadata(document_id, user["id"])
    file_path = service.get_file_path(document_id, user["id"])
    service.set_processing_status(document_id, "extracting", user["id"])
    try:
        result = extractor.extract(document_id, metadata, file_path)
        service.set_processing_status(
            document_id,
            "extracted" if result["extraction_status"] == "completed" else "processing_failed",
            user["id"],
        )
        return ExtractionContent(**result)
    except HTTPException:
        service.set_processing_status(document_id, "processing_failed", user["id"])
        raise


@router.get("/{document_id}/content", response_model=ExtractionContent)
def get_document_content(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
    extractor: DocumentExtractor = Depends(get_document_extractor),
    user: dict[str, str] = Depends(get_current_user),
) -> ExtractionContent:
    """Retrieve persisted extracted content."""
    metadata = service.get_metadata(document_id, user["id"])
    return ExtractionContent(**extractor.get_content(document_id, metadata))


@router.get("/{document_id}/extraction-status", response_model=ExtractionStatus)
def get_extraction_status(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
    extractor: DocumentExtractor = Depends(get_document_extractor),
    user: dict[str, str] = Depends(get_current_user),
) -> ExtractionStatus:
    """Retrieve extraction status without returning the full text."""
    metadata = service.get_metadata(document_id, user["id"])
    return ExtractionStatus(**extractor.get_status(document_id, metadata))


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> DocumentResponse:
    """Get safe metadata for one document."""
    return DocumentResponse(**service.get_document(document_id, user["id"]))


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
    extractor: DocumentExtractor = Depends(get_document_extractor),
    chunker: ChunkingService = Depends(get_chunking_service),
    embeddings: EmbeddingService = Depends(get_embedding_service),
    chroma: ChromaService = Depends(get_chroma_service),
    user: dict[str, str] = Depends(get_current_user),
) -> None:
    """Delete vectors, embeddings, chunks, extracted content, and original file safely."""
    service.get_metadata(document_id, user["id"])
    chroma.delete_index(document_id)
    embeddings.delete_embeddings(document_id)
    chunker.delete_chunks(document_id)
    extractor.delete_extraction(document_id)
    service.delete_document(document_id, user["id"])


@router.post("/{document_id}/chunk", response_model=ChunkListResponse)
def chunk_document(
    document_id: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    service: ChunkingService = Depends(get_chunking_service),
    document_service: DocumentService = Depends(get_document_service),
    embeddings: EmbeddingService = Depends(get_embedding_service),
    chroma: ChromaService = Depends(get_chroma_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ChunkListResponse:
    document_service.get_metadata(document_id, user["id"])
    """Generate chunks and invalidate embeddings and vectors created from older chunks."""
    try:
        result = ChunkListResponse(**service.chunk(document_id, chunk_size, chunk_overlap))
        chroma.delete_index(document_id)
        embeddings.delete_embeddings(document_id)
        document_service.set_processing_status(document_id, "chunked", user["id"])
        return result
    except HTTPException:
        document_service.set_processing_status(document_id, "processing_failed", user["id"])
        raise


@router.post("/{document_id}/reindex", response_model=ReindexResponse)
def reindex_document(
    document_id: str,
    request: ReindexRequest,
    service: ReindexService = Depends(get_reindex_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ReindexResponse:
    document_service.get_metadata(document_id, user["id"])
    """Preview changes by default; re-index only after explicit confirmation."""
    return ReindexResponse(**service.reindex(
        document_id,
        request.chunk_size,
        request.chunk_overlap,
        request.confirm,
    ))


@router.get("/{document_id}/chunks", response_model=ChunkListResponse)
def get_document_chunks(
    document_id: str,
    service: ChunkingService = Depends(get_chunking_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ChunkListResponse:
    document_service.get_metadata(document_id, user["id"])
    """Retrieve persisted chunks for a document."""
    return ChunkListResponse(**service.list_chunks(document_id))


@router.get("/{document_id}/chunk-status", response_model=ChunkStatus)
def get_document_chunk_status(
    document_id: str,
    service: ChunkingService = Depends(get_chunking_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ChunkStatus:
    document_service.get_metadata(document_id, user["id"])
    """Retrieve chunk status and configuration statistics."""
    return ChunkStatus(**service.get_status(document_id))


@router.delete("/{document_id}/chunks", status_code=204)
def delete_document_chunks(
    document_id: str,
    service: ChunkingService = Depends(get_chunking_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> None:
    document_service.get_metadata(document_id, user["id"])
    """Delete persisted chunks while preserving extracted content."""
    service.delete_chunks(document_id)


@router.post("/{document_id}/embed", response_model=EmbeddingListResponse)
def embed_document(
    document_id: str,
    batch_size: int = 32,
    service: EmbeddingService = Depends(get_embedding_service),
    chroma: ChromaService = Depends(get_chroma_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> EmbeddingListResponse:
    document_service.get_metadata(document_id, user["id"])
    """Generate embeddings and invalidate the previous Chroma index."""
    try:
        result = EmbeddingListResponse(**service.embed_document(document_id, batch_size))
        chroma.delete_index(document_id)
        document_service.set_processing_status(document_id, "embedded", user["id"])
        return result
    except HTTPException:
        document_service.set_processing_status(document_id, "processing_failed", user["id"])
        raise


@router.get("/{document_id}/embeddings", response_model=EmbeddingListResponse)
def get_document_embeddings(
    document_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> EmbeddingListResponse:
    document_service.get_metadata(document_id, user["id"])
    """Retrieve persisted embeddings for a document."""
    return EmbeddingListResponse(**service.list_embeddings(document_id))


@router.get("/{document_id}/embedding-status", response_model=EmbeddingStatus)
def get_document_embedding_status(
    document_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> EmbeddingStatus:
    document_service.get_metadata(document_id, user["id"])
    """Retrieve embedding progress and model statistics."""
    return EmbeddingStatus(**service.get_status(document_id))


@router.get("/{document_id}/chunks/{chunk_id}/embedding", response_model=ChunkEmbedding)
def get_chunk_embedding(
    document_id: str,
    chunk_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> ChunkEmbedding:
    document_service.get_metadata(document_id, user["id"])
    """Retrieve one embedding by document and chunk ID."""
    return ChunkEmbedding(**service.get_by_chunk(document_id, chunk_id))


@router.delete("/{document_id}/embeddings", status_code=204)
def delete_document_embeddings(
    document_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    document_service: DocumentService = Depends(get_document_service),
    user: dict[str, str] = Depends(get_current_user),
) -> None:
    document_service.get_metadata(document_id, user["id"])
    """Delete embeddings while preserving original chunks."""
    service.delete_embeddings(document_id)
