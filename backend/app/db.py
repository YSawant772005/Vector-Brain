"""PostgreSQL + pgvector connection pool and query helpers."""

import logging
from pathlib import Path
from typing import Any

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

logger = logging.getLogger(__name__)

INIT_SQL_PATH = Path(__file__).resolve().parent.parent / "db" / "init.sql"

_pool: ConnectionPool | None = None


def _configure_connection(conn: psycopg.Connection[Any]) -> None:
    """Register pgvector adapter on new pooled connections."""
    try:
        register_vector(conn)
    except psycopg.ProgrammingError:
        logger.debug("pgvector type not yet available during connection configure")


def format_vector(embedding: list[float]) -> str:
    """Format an embedding float list as a pgvector literal string."""
    return "[" + ",".join(f"{float(val):.8f}" for val in embedding) + "]"


def _normalize_dsn(dsn: str) -> str:
    """Normalize postgres:// scheme to postgresql:// for psycopg."""
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://") :]
    return dsn


def ensure_schema(database_url: str | None = None) -> None:
    """Execute db/init.sql idempotently to ensure extension, tables, and indexes exist."""
    dsn = _normalize_dsn(database_url or settings.database_url)
    sql = INIT_SQL_PATH.read_text(encoding="utf-8")
    with psycopg.connect(dsn, autocommit=True, connect_timeout=15) as conn:
        conn.execute(sql)
        register_vector(conn)


def init_pool(database_url: str | None = None) -> ConnectionPool:
    """Initialize and open the module-level psycopg connection pool."""
    global _pool
    if _pool is not None:
        return _pool

    dsn = _normalize_dsn(database_url or settings.database_url)
    _pool = ConnectionPool(
        conninfo=dsn,
        min_size=1,
        max_size=10,
        open=True,
        timeout=15.0,
        check=ConnectionPool.check_connection,
        configure=_configure_connection,
        kwargs={"row_factory": dict_row, "connect_timeout": 15},
    )
    return _pool


def close_pool() -> None:
    """Close the module-level connection pool if open."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def get_pool() -> ConnectionPool:
    """Return active connection pool, initializing lazily if needed."""
    if _pool is None:
        return init_pool()
    return _pool


def check_health() -> bool:
    """Verify PostgreSQL database connectivity."""
    pool = get_pool()
    with pool.connection() as conn:
        row = conn.execute("SELECT 1 AS ok").fetchone()
        return bool(row and row["ok"] == 1)


def insert_document_with_chunks(
    filename: str,
    file_size: int,
    page_count: int,
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Insert a source document and all of its embedded chunks atomically."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.transaction():
            doc_row = conn.execute(
                """
                INSERT INTO source_documents (filename, file_size, page_count, chunk_count, status)
                VALUES (%s, %s, %s, %s, 'ready')
                RETURNING id, filename, file_size, page_count, chunk_count, status, created_at
                """,
                (filename, file_size, page_count, len(chunks)),
            ).fetchone()
            if doc_row is None:
                raise RuntimeError("Failed to insert source_documents row")

            doc_id = doc_row["id"]
            if chunks:
                rows_to_insert = [
                    (
                        doc_id,
                        filename,
                        chunk["page_number"],
                        chunk["chunk_index"],
                        chunk["content"],
                        format_vector(chunk["embedding"]),
                    )
                    for chunk in chunks
                ]
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO document_chunks
                            (document_id, filename, page_number, chunk_index, content, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s::vector)
                        """,
                        rows_to_insert,
                    )
            return dict(doc_row)


def list_documents() -> list[dict[str, Any]]:
    """Return all uploaded source documents ordered newest first."""
    pool = get_pool()
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, file_size, page_count, chunk_count, status, created_at
            FROM source_documents
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]


def delete_document(document_id: int) -> bool:
    """Delete a source document (and cascaded chunks) by ID. Returns True if found."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.transaction():
            row = conn.execute(
                "DELETE FROM source_documents WHERE id = %s RETURNING id",
                (document_id,),
            ).fetchone()
            return row is not None


def search_similar_chunks(
    query_embedding: list[float],
    top_k: int = 5,
    all_docs: bool = True,
    document_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Find top-K document chunks ordered by pgvector cosine distance (<=>)."""
    if not all_docs and not document_ids:
        return []

    vec_literal = format_vector(query_embedding)
    pool = get_pool()
    with pool.connection() as conn:
        if all_docs:
            rows = conn.execute(
                """
                SELECT
                    id,
                    document_id,
                    filename,
                    page_number,
                    chunk_index,
                    content,
                    1 - (embedding <=> %s::vector) AS similarity
                FROM document_chunks
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (vec_literal, vec_literal, top_k),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    id,
                    document_id,
                    filename,
                    page_number,
                    chunk_index,
                    content,
                    1 - (embedding <=> %s::vector) AS similarity
                FROM document_chunks
                WHERE document_id = ANY(%s)
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (vec_literal, document_ids, vec_literal, top_k),
            ).fetchall()

    return [
        {
            "chunk_id": row["id"],
            "document_id": row["document_id"],
            "filename": row["filename"],
            "page_number": row["page_number"],
            "chunk_index": row["chunk_index"],
            "content": row["content"],
            "similarity": float(row["similarity"]),
        }
        for row in rows
    ]
