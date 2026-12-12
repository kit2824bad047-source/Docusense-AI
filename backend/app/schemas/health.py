"""Response schemas for health-check endpoints."""

from pydantic import BaseModel


class HealthCheckResponse(BaseModel):
    """Structured payload returned by GET /api/health."""

    status: str
    service: str
    tagline: str
    version: str
    environment: str
    timestamp: str
    python_version: str


class ReadinessCheckResponse(BaseModel):
    """Sanitized dependency status used by deployment health probes."""

    status: str
    checks: dict[str, bool]

