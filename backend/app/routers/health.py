"""Health check endpoint."""

import logging

from fastapi import APIRouter

from app import db
from app.config import settings
from app.models import HealthResponse
from app.services.rag import is_groq_configured

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return database connectivity, Groq key status, and embedding model name."""
    db_ok = False
    try:
        db_ok = db.check_health()
    except Exception as exc:
        logger.warning("Health check DB ping failed: %s", exc)

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        database="connected" if db_ok else "disconnected",
        groq_configured=is_groq_configured(),
        embedding_model=settings.embedding_model,
    )
