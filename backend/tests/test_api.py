"""Unit and integration tests for FastAPI endpoints with mocked DB, embeddings, and Groq."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import db as app_db
from app.config import settings
from app.main import app
from app.routers import chat as chat_router
from app.routers import documents as docs_router
from app.routers import health as health_router
from app.services import rag as rag_service


@pytest.fixture(autouse=True)
def _mock_db_lifespan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent TestClient lifespan from attempting real PostgreSQL connections in unit tests."""
    monkeypatch.setattr(app_db, "ensure_schema", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_db, "init_pool", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_db, "close_pool", lambda: None)


def _sample_doc(doc_id: int = 1) -> dict:
    return {
        "id": doc_id,
        "filename": "notes.pdf",
        "file_size": 2048,
        "page_count": 3,
        "chunk_count": 4,
        "status": "ready",
        "created_at": datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc),
    }


def _sample_chunk(doc_id: int = 1, page: int = 2) -> dict:
    return {
        "chunk_id": 10,
        "document_id": doc_id,
        "filename": "notes.pdf",
        "page_number": page,
        "chunk_index": 1,
        "content": "pgvector supports HNSW indexes using cosine distance (<=>).",
        "similarity": 0.91,
    }


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_line = line.split(":", 1)[1].strip()
        events.append((event_name, json.loads(data_line)))
    return events


def test_health_ok_and_degraded(monkeypatch) -> None:
    monkeypatch.setattr(health_router.db, "check_health", lambda: True)
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_key")

    with TestClient(app) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["groq_configured"] is True

    monkeypatch.setattr(health_router.db, "check_health", lambda: False)
    monkeypatch.setattr(settings, "groq_api_key", "")
    with TestClient(app) as client:
        resp2 = client.get("/api/health")
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["status"] == "degraded"
    assert body2["database"] == "disconnected"
    assert body2["groq_configured"] is False


def test_list_and_delete_documents(monkeypatch) -> None:
    monkeypatch.setattr(docs_router.db, "list_documents", lambda: [_sample_doc(1)])
    monkeypatch.setattr(docs_router.db, "delete_document", lambda doc_id: doc_id == 1)

    with TestClient(app) as client:
        list_resp = client.get("/api/documents")
        assert list_resp.status_code == 200
        docs = list_resp.json()["documents"]
        assert len(docs) == 1
        assert docs[0]["filename"] == "notes.pdf"

        del_ok = client.delete("/api/documents/1")
        assert del_ok.status_code == 200
        assert del_ok.json() == {"deleted": True, "id": 1}

        del_missing = client.delete("/api/documents/999")
        assert del_missing.status_code == 404


def test_upload_validation_and_ingestion(monkeypatch) -> None:
    with TestClient(app) as client:
        empty_resp = client.post(
            "/api/documents/upload",
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        assert empty_resp.status_code == 400

        bad_ext_resp = client.post(
            "/api/documents/upload",
            files={"file": ("image.png", b"PNGDATA", "image/png")},
        )
        assert bad_ext_resp.status_code == 400

    monkeypatch.setattr(
        docs_router,
        "parse_document_bytes",
        lambda filename, content: ([(1, "Alpha paragraph."), (2, "Beta paragraph.")], 2),
    )
    monkeypatch.setattr(
        docs_router.embedding_service,
        "embed_texts",
        lambda texts: [[0.01] * 384 for _ in texts],
    )
    captured = {}

    def _fake_insert(filename: str, file_size: int, page_count: int, chunks: list[dict]) -> dict:
        captured["filename"] = filename
        captured["page_count"] = page_count
        captured["chunks"] = chunks
        return {
            **_sample_doc(7),
            "filename": filename,
            "file_size": file_size,
            "page_count": page_count,
            "chunk_count": len(chunks),
        }

    monkeypatch.setattr(docs_router.db, "insert_document_with_chunks", _fake_insert)

    with TestClient(app) as client:
        ok_resp = client.post(
            "/api/documents/upload",
            files={"file": ("lecture.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )
    assert ok_resp.status_code == 201
    data = ok_resp.json()
    assert data["document"]["id"] == 7
    assert data["document"]["filename"] == "lecture.pdf"
    assert data["document"]["page_count"] == 2
    assert data["document"]["chunk_count"] == 2
    assert len(captured["chunks"][0]["embedding"]) == 384


def test_chat_when_no_documents_indexed(monkeypatch) -> None:
    monkeypatch.setattr(rag_service.embedding_service, "embed_query", lambda q: [0.1] * 384)
    monkeypatch.setattr(rag_service.db, "search_similar_chunks", lambda **kwargs: [])

    with TestClient(app) as client:
        json_resp = client.post(
            "/api/chat",
            json={"question": "What is pgvector?", "allDocs": True, "stream": False},
        )
        assert json_resp.status_code == 200
        body = json_resp.json()
        assert body["sources"] == []
        assert "upload" in body["answer"].lower()

        sse_resp = client.post(
            "/api/chat",
            json={"question": "What is pgvector?", "allDocs": True, "stream": True},
        )
        assert sse_resp.status_code == 200
        events = _parse_sse_events(sse_resp.text)
        names = [name for name, _ in events]
        assert names == ["sources", "token", "done"]
        assert events[0][1]["sources"] == []


def test_chat_missing_groq_key_handled_cleanly(monkeypatch) -> None:
    monkeypatch.setattr(rag_service.embedding_service, "embed_query", lambda q: [0.1] * 384)
    monkeypatch.setattr(
        rag_service.db,
        "search_similar_chunks",
        lambda **kwargs: [_sample_chunk()],
    )
    monkeypatch.setattr(settings, "groq_api_key", "")

    with TestClient(app) as client:
        json_resp = client.post(
            "/api/chat",
            json={"question": "How does HNSW work?", "stream": False},
        )
        assert json_resp.status_code == 503
        assert "GROQ_API_KEY" in json_resp.json()["detail"]

        sse_resp = client.post(
            "/api/chat",
            json={"question": "How does HNSW work?", "stream": True},
        )
        assert sse_resp.status_code == 200
        events = _parse_sse_events(sse_resp.text)
        assert events[0][0] == "sources"
        assert len(events[0][1]["sources"]) == 1
        assert events[1][0] == "error"
        assert "GROQ_API_KEY" in events[1][1]["error"]


def test_chat_streaming_and_non_streaming_with_mock_groq(monkeypatch) -> None:
    monkeypatch.setattr(rag_service.embedding_service, "embed_query", lambda q: [0.1] * 384)
    monkeypatch.setattr(
        rag_service.db,
        "search_similar_chunks",
        lambda **kwargs: [_sample_chunk()],
    )
    monkeypatch.setattr(settings, "groq_api_key", "gsk_valid_test")

    class _FakeCompletions:
        def create(self, *, model, messages, temperature, stream):
            if stream:
                return iter(
                    [
                        SimpleNamespace(
                            choices=[SimpleNamespace(delta=SimpleNamespace(content="HNSW uses "))]
                        ),
                        SimpleNamespace(
                            choices=[
                                SimpleNamespace(
                                    delta=SimpleNamespace(content="cosine distance [notes.pdf, p. 2].")
                                )
                            ]
                        ),
                    ]
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="HNSW uses cosine distance [notes.pdf, p. 2].")
                    )
                ]
            )

    class _FakeGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(completions=_FakeCompletions())

    monkeypatch.setattr(rag_service, "Groq", _FakeGroq)

    with TestClient(app) as client:
        non_stream = client.post(
            "/api/chat",
            json={"question": "How does HNSW work?", "stream": False},
        )
        assert non_stream.status_code == 200
        data = non_stream.json()
        assert "[notes.pdf, p. 2]" in data["answer"]
        assert len(data["sources"]) == 1
        assert data["retrieval_ms"] >= 0
        assert data["latency_ms"] >= 0

        streamed = client.post(
            "/api/chat",
            json={"question": "How does HNSW work?", "stream": True},
        )
        assert streamed.status_code == 200
        events = _parse_sse_events(streamed.text)
        assert events[0][0] == "sources"
        tokens = [payload["token"] for name, payload in events if name == "token"]
        assert "".join(tokens) == "HNSW uses cosine distance [notes.pdf, p. 2]."
        assert events[-1][0] == "done"
        assert "latency_ms" in events[-1][1]


def test_chat_rejects_blank_question() -> None:
    with TestClient(app) as client:
        resp = client.post("/api/chat", json={"question": "   "})
    assert resp.status_code == 422
