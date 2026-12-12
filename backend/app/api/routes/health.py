"""Health check API endpoint."""

from datetime import datetime, timezone
import os
import platform
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import Settings, get_settings
from app.schemas.health import HealthCheckResponse, ReadinessCheckResponse
from app.services.chroma_service import ChromaService
from app.services.llm_service import LLMService

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthCheckResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthCheckResponse:
    """Return real-time operational status and runtime metadata for the API service."""
    return HealthCheckResponse(
        status="healthy",
        service=settings.APP_NAME,
        tagline=settings.APP_TAGLINE,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc).isoformat(),
        python_version=platform.python_version(),
    )


@router.get(
    "/health/ready",
    response_model=ReadinessCheckResponse,
    summary="Dependency readiness check",
)
def readiness_check(
    settings: Settings = Depends(get_settings),
) -> ReadinessCheckResponse:
    """Report only whether required storage, retrieval, and Gemini configuration are available."""
    uploads_ready = _writable_directory(settings.UPLOAD_DIR)
    chroma_storage_ready = _writable_directory(settings.CHROMA_PERSIST_DIR)
    chroma_ready = False
    if uploads_ready and chroma_storage_ready:
        try:
            ChromaService(
                settings.UPLOAD_DIR,
                settings.CHROMA_PERSIST_DIR,
            ).check_collection()
            chroma_ready = True
        except HTTPException:
            chroma_ready = False

    checks = {
        "uploads_storage": uploads_ready,
        "chroma_storage": chroma_storage_ready,
        "chroma_collection": chroma_ready,
        "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
    }
    result = ReadinessCheckResponse(
        status="ready" if all(checks.values()) else "not_ready",
        checks=checks,
    )
    if result.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=result.model_dump(),
        )
    return result


def _writable_directory(directory: str) -> bool:
    path = Path(directory)
    return path.is_dir() and os.access(path, os.R_OK | os.W_OK)

