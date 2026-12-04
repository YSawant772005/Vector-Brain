"""RAG chat endpoint supporting SSE streaming and JSON responses."""

import time

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from app.models import ChatRequest, ChatResponse
from app.services.rag import (
    GroqConfigurationError,
    generate_groq_answer,
    retrieve_chunks,
    stream_groq_answer,
)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> StreamingResponse | ChatResponse:
    """Retrieve matching chunks from pgvector and generate a grounded Groq response."""
    t_start = time.perf_counter()
    chunks, retrieval_ms = retrieve_chunks(
        question=req.question,
        all_docs=req.allDocs,
        document_ids=req.documentIds,
        top_k=req.topK,
    )

    if req.stream:
        return StreamingResponse(
            stream_groq_answer(
                question=req.question,
                chunks=chunks,
                retrieval_ms=retrieval_ms,
                start_time=t_start,
                all_docs=req.allDocs,
                document_ids=req.documentIds,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    try:
        return generate_groq_answer(
            question=req.question,
            chunks=chunks,
            retrieval_ms=retrieval_ms,
            start_time=t_start,
            all_docs=req.allDocs,
            document_ids=req.documentIds,
        )
    except GroqConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Groq inference failed: {exc}",
        ) from exc
