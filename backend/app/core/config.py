"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent


class Settings(BaseSettings):
    """Runtime settings for the DocuSense AI backend service."""

    APP_NAME: str = "DocuSense AI"
    APP_TAGLINE: str = "Upload. Understand. Ask. Discover."
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    API_PREFIX: str = "/api"
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    CHROMA_PERSIST_DIR: str = str(BASE_DIR / "chroma_db")
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    RAG_DEFAULT_TOP_K: int = 5
    RAG_MAX_CONTEXT_CHARS: int = 12000
    RAG_MAX_COSINE_DISTANCE: float = 0.85
    RAG_SEMANTIC_WEIGHT: float = 0.65
    RAG_KEYWORD_WEIGHT: float = 0.35
    RAG_RETRIEVAL_CANDIDATE_MULTIPLIER: int = 4
    RAG_RERANK_ENABLED: bool = True
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 900
    AUTH_RATE_LIMIT_MAX_REQUESTS: int = 5

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> List[str]:
        """Support comma-separated origins string or list of origins."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

