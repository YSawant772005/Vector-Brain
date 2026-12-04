"""FastAPI application entrypoint for Vector-Brain backend."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import db
from app.config import settings
from app.routers import chat, documents, health

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize PostgreSQL schema and connection pool on startup and close cleanly on shutdown."""
    try:
        db.ensure_schema()
        db.init_pool()
    except Exception as exc:
        logger.warning("Database initialization skipped/deferred during startup: %s", exc)
    yield
    db.close_pool()


app = FastAPI(
    title="Vector-Brain API",
    description="Multi-document Research AI backend powered by Docling, FastEmbed, pgvector, and Groq.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(documents.router)
app.include_router(chat.router)
