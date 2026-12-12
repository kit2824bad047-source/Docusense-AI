"""FastAPI entry point for the DocuSense AI backend."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings

settings = get_settings()


def validate_production_settings(runtime_settings: Settings) -> None:
    if runtime_settings.ENVIRONMENT.casefold() != "production":
        return

    problems = []
    if not runtime_settings.GEMINI_API_KEY.strip():
        problems.append("GEMINI_API_KEY is required")
    if runtime_settings.DEBUG:
        problems.append("DEBUG must be false")
    if "CORS_ORIGINS" not in runtime_settings.model_fields_set:
        problems.append("CORS_ORIGINS must be explicitly configured")
    if not runtime_settings.CORS_ORIGINS or any(
        origin == "*" or "*" in origin
        for origin in runtime_settings.CORS_ORIGINS
    ):
        problems.append("CORS_ORIGINS must not contain wildcard origins")
    for origin in runtime_settings.CORS_ORIGINS:
        parsed = urlsplit(origin)
        local_http = (
            parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1"}
        )
        if (
            not parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or (parsed.scheme != "https" and not local_http)
        ):
            problems.append("production CORS origins must use HTTPS (localhost is allowed for local Compose)")
            break
    if problems:
        raise RuntimeError(
            "Invalid production configuration: " + "; ".join(problems) + "."
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure local storage directories exist on startup."""
    validate_production_settings(settings)
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    Path(settings.CHROMA_PERSIST_DIR).mkdir(parents=True, exist_ok=True)
    yield


def create_application() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.APP_NAME,
        description=f"{settings.APP_NAME} Backend API — {settings.APP_TAGLINE}",
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
        max_age=600,
    )

    application.include_router(api_router, prefix=settings.API_PREFIX)
    return application


app = create_application()

