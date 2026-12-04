"""Pydantic request and response schemas for Vector-Brain API."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class DocumentOut(BaseModel):
    """Metadata for an ingested source document."""

    id: int
    filename: str
    file_size: int
    page_count: int
    chunk_count: int
    status: str
    created_at: datetime


class DocumentListResponse(BaseModel):
    """Response payload listing uploaded documents."""

    documents: list[DocumentOut]


class UploadResponse(BaseModel):
    """Response payload returned after document ingestion."""

    document: DocumentOut
    message: str = "Document ingested successfully"


class ChatRequest(BaseModel):
    """Request payload for RAG question answering."""

    question: str = Field(..., min_length=1, description="User question")
    allDocs: bool = True
    documentIds: list[int] | None = None
    topK: int = Field(default=5, ge=1, le=20)
    stream: bool = True

    @field_validator("question")
    @classmethod
    def _validate_non_empty_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question must not be empty")
        return cleaned


class SourceCitation(BaseModel):
    """Retrieved document chunk with cosine similarity score."""

    chunk_id: int
    document_id: int
    filename: str
    page_number: int
    chunk_index: int
    content: str
    similarity: float


class ChatResponse(BaseModel):
    """Non-streaming RAG response payload."""

    answer: str
    sources: list[SourceCitation]
    retrieval_ms: float
    latency_ms: float


class HealthResponse(BaseModel):
    """API health status response."""

    status: str
    database: str
    groq_configured: bool
    embedding_model: str
