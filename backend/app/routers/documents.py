"""Document upload, listing, and deletion endpoints."""

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app import db
from app.config import settings
from app.models import DocumentListResponse, DocumentOut, UploadResponse
from app.services.embeddings import embedding_service
from app.services.parser import DocumentParseError, chunk_pages, parse_document_bytes

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/documents", response_model=DocumentListResponse)
def get_documents() -> DocumentListResponse:
    """List all uploaded source documents."""
    rows = db.list_documents()
    return DocumentListResponse(documents=[DocumentOut(**row) for row in rows])


@router.post(
    "/documents/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
)
@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def upload_document(file: UploadFile = File(...)) -> UploadResponse:
    """Ingest a PDF (or TXT/MD) document: parse pages, chunk, embed, and store in pgvector."""
    raw_name = file.filename or ""
    safe_filename = Path(raw_name).name.strip()
    if not safe_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must include a filename.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        pages, page_count = parse_document_bytes(safe_filename, content)
    except DocumentParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    chunks = chunk_pages(
        pages=pages,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No text chunks could be extracted from the uploaded file.",
        )

    embeddings = embedding_service.embed_texts([chunk["content"] for chunk in chunks])
    for chunk, vector in zip(chunks, embeddings):
        chunk["embedding"] = vector

    doc_row = db.insert_document_with_chunks(
        filename=safe_filename,
        file_size=len(content),
        page_count=page_count,
        chunks=chunks,
    )
    return UploadResponse(document=DocumentOut(**doc_row))


@router.delete("/documents/{document_id}")
def delete_document(document_id: int) -> dict[str, bool | int]:
    """Delete a source document and all of its vector chunks."""
    deleted = db.delete_document(document_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {document_id} not found.",
        )
    return {"deleted": True, "id": document_id}
