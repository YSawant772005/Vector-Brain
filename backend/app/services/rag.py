"""RAG retrieval, grounded prompt construction, and Groq inference/streaming."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any

from groq import Groq

from app import db
from app.config import settings
from app.models import ChatResponse, SourceCitation
from app.services.embeddings import embedding_service

SYSTEM_PROMPT = (
    "You are Vector-Brain, a precise research and study assistant. "
    "Answer the user's question concisely and accurately using ONLY the provided document excerpts below. "
    "Always cite supporting facts inline using the format [filename, p. page_number]. "
    "If the provided excerpts do not contain enough information to answer the question, "
    "clearly state that the uploaded documents do not contain the answer and do not invent details."
)


class GroqConfigurationError(RuntimeError):
    """Raised when GROQ_API_KEY is missing or unset."""


def is_groq_configured() -> bool:
    """Return True if a non-placeholder GROQ_API_KEY is present."""
    key = (settings.groq_api_key or "").strip()
    return bool(key) and key != "your_groq_api_key_here"


def _get_groq_client() -> Groq:
    """Create a Groq API client or raise GroqConfigurationError if unconfigured."""
    if not is_groq_configured():
        raise GroqConfigurationError(
            "GROQ_API_KEY is not configured. Set a valid key in .env to enable LLM answers."
        )
    return Groq(api_key=settings.groq_api_key.strip())


def format_sse(event: str, payload: dict[str, Any]) -> str:
    """Format a named Server-Sent Event frame."""
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


def retrieve_chunks(
    question: str,
    all_docs: bool = True,
    document_ids: list[int] | None = None,
    top_k: int | None = None,
) -> tuple[list[SourceCitation], float]:
    """Embed the question and retrieve top-K matching chunks via pgvector cosine distance."""
    if not all_docs and not document_ids:
        return [], 0.0

    t0 = time.perf_counter()
    k = top_k or settings.top_k
    query_vec = embedding_service.embed_query(question)
    rows = db.search_similar_chunks(
        query_embedding=query_vec,
        top_k=k,
        all_docs=all_docs,
        document_ids=document_ids,
    )
    citations = [SourceCitation(**row) for row in rows]
    retrieval_ms = round((time.perf_counter() - t0) * 1000, 2)
    return citations, retrieval_ms


def build_messages(question: str, chunks: list[SourceCitation]) -> list[dict[str, str]]:
    """Construct system + user chat messages grounded in retrieved document chunks."""
    context_blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        context_blocks.append(
            f"[Excerpt {idx} | {chunk.filename}, p. {chunk.page_number} | similarity={chunk.similarity:.3f}]\n"
            f"{chunk.content}"
        )

    context_text = "\n\n---\n\n".join(context_blocks)
    user_prompt = (
        f"Document Excerpts:\n{context_text}\n\n"
        f"Question: {question}\n\n"
        "Provide a clear, well-structured answer grounded strictly in the excerpts above with [filename, p. page_number] citations."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _no_context_message(all_docs: bool, document_ids: list[int] | None) -> str:
    if not all_docs and not document_ids:
        return "No documents are currently selected. Select at least one document or enable 'All documents' and try again."
    return (
        "No matching document excerpts were found because no indexed documents are available yet. "
        "Please upload one or more PDF files first."
    )


def generate_groq_answer(
    question: str,
    chunks: list[SourceCitation],
    retrieval_ms: float,
    start_time: float | None = None,
    all_docs: bool = True,
    document_ids: list[int] | None = None,
) -> ChatResponse:
    """Run synchronous Groq chat completion for non-streaming requests."""
    t_start = start_time if start_time is not None else time.perf_counter()

    if not chunks:
        latency_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return ChatResponse(
            answer=_no_context_message(all_docs, document_ids),
            sources=[],
            retrieval_ms=retrieval_ms,
            latency_ms=latency_ms,
        )

    client = _get_groq_client()
    messages = build_messages(question, chunks)
    completion = client.chat.completions.create(
        model=settings.groq_model,
        messages=messages,
        temperature=0.2,
        stream=False,
    )
    answer = completion.choices[0].message.content or ""
    latency_ms = round((time.perf_counter() - t_start) * 1000, 2)
    return ChatResponse(
        answer=answer,
        sources=chunks,
        retrieval_ms=retrieval_ms,
        latency_ms=latency_ms,
    )


def stream_groq_answer(
    question: str,
    chunks: list[SourceCitation],
    retrieval_ms: float = 0.0,
    start_time: float | None = None,
    all_docs: bool = True,
    document_ids: list[int] | None = None,
) -> Iterator[str]:
    """Yield SSE frames (`sources`, `token`, `done`, or `error`) from Groq streaming."""
    t_start = start_time if start_time is not None else time.perf_counter()

    yield format_sse(
        "sources",
        {
            "sources": [chunk.model_dump() for chunk in chunks],
            "retrieval_ms": retrieval_ms,
        },
    )

    if not chunks:
        yield format_sse("token", {"token": _no_context_message(all_docs, document_ids)})
        latency_ms = round((time.perf_counter() - t_start) * 1000, 2)
        yield format_sse("done", {"retrieval_ms": retrieval_ms, "latency_ms": latency_ms})
        return

    try:
        client = _get_groq_client()
        messages = build_messages(question, chunks)
        stream = client.chat.completions.create(
            model=settings.groq_model,
            messages=messages,
            temperature=0.2,
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield format_sse("token", {"token": delta})
    except GroqConfigurationError as exc:
        yield format_sse("error", {"error": str(exc)})
        return
    except Exception as exc:
        yield format_sse("error", {"error": f"Groq inference failed: {exc}"})
        return

    latency_ms = round((time.perf_counter() - t_start) * 1000, 2)
    yield format_sse("done", {"retrieval_ms": retrieval_ms, "latency_ms": latency_ms})
