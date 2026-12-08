"""Document parsing (lightweight pypdf or Docling) and page-preserving text chunking."""

from __future__ import annotations

import inspect
import io
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from app.config import settings

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}
VALID_PARSER_MODES = {"fast", "docling", "auto"}

_converter: Any = None


class DocumentParseError(ValueError):
    """Raised when an uploaded file cannot be parsed or is unsupported."""


class UnsupportedFileError(DocumentParseError):
    """Raised when an uploaded file extension is not supported."""


class EmptyDocumentError(DocumentParseError):
    """Raised when an uploaded file contains no extractable text."""


def _get_converter() -> Any:
    """Lazily initialize and cache a Docling DocumentConverter instance."""
    global _converter
    if _converter is None:
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        from docling.document_converter import DocumentConverter

        _converter = DocumentConverter()
    return _converter


def _normalize_text(text: str) -> str:
    """Normalize line endings and collapse excessive blank lines."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _extract_pages_from_docling_document(doc: Any) -> tuple[list[tuple[int, str]], int]:
    """Extract (page_number, text) pairs and total page count from a DoclingDocument."""
    pages_dict = getattr(doc, "pages", None) or {}
    page_numbers = sorted(int(p) for p in pages_dict.keys()) if pages_dict else []

    pages_out: list[tuple[int, str]] = []
    export_fn = getattr(doc, "export_to_markdown", None)
    supports_page_no = False
    if callable(export_fn):
        try:
            sig = inspect.signature(export_fn)
            supports_page_no = "page_no" in sig.parameters
        except (TypeError, ValueError):
            supports_page_no = False

    if supports_page_no and page_numbers:
        for page_no in page_numbers:
            page_text = _normalize_text(export_fn(page_no=page_no) or "")
            if page_text:
                pages_out.append((page_no, page_text))
        if pages_out:
            return pages_out, max(len(page_numbers), max(page_numbers))

    # Fallback: group document items by provenance page_no
    grouped: dict[int, list[str]] = {}
    max_page = max(page_numbers) if page_numbers else 1
    iterate_items = getattr(doc, "iterate_items", None)
    if callable(iterate_items):
        for entry in iterate_items():
            item = entry[0] if isinstance(entry, tuple) else entry
            prov = getattr(item, "prov", None)
            page_no = int(prov[0].page_no) if prov else 1
            max_page = max(max_page, page_no)

            text = getattr(item, "text", None)
            if not text and hasattr(item, "export_to_markdown"):
                try:
                    text = item.export_to_markdown(doc=doc)
                except TypeError:
                    text = item.export_to_markdown()
            if text and str(text).strip():
                grouped.setdefault(page_no, []).append(str(text).strip())

        for page_no in sorted(grouped.keys()):
            joined = _normalize_text("\n\n".join(grouped[page_no]))
            if joined:
                pages_out.append((page_no, joined))

    if not pages_out and callable(export_fn):
        full_md = _normalize_text(export_fn() or "")
        if full_md:
            pages_out.append((1, full_md))

    page_count = len(page_numbers) if page_numbers else max_page
    return pages_out, max(page_count, len(pages_out))


def _parse_pdf_fast(content: bytes) -> tuple[list[tuple[int, str]], int]:
    """Extract per-page text with pypdf for low-memory, sub-second PDF ingestion."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    total_pages = len(reader.pages)
    pages_out: list[tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = _normalize_text(page.extract_text() or "")
        if text:
            pages_out.append((idx, text))
    return pages_out, max(total_pages, len(pages_out))


def _parse_pdf_docling(filename: str, content: bytes) -> tuple[list[tuple[int, str]], int]:
    """Extract per-page text with Docling DocumentConverter."""
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
            tmp_file.write(content)
            tmp_path = tmp_file.name

        converter = _get_converter()
        result = converter.convert(tmp_path)
        return _extract_pages_from_docling_document(result.document)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(f"Failed to parse PDF '{filename}': {exc}") from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def parse_document_bytes(
    filename: str,
    content: bytes,
    parser_mode: str | None = None,
) -> tuple[list[tuple[int, str]], int]:
    """Parse uploaded file bytes into per-page text tuples and total page count.

    `parser_mode` controls PDF extraction (defaults to `settings.pdf_parser`):
    - `fast`: lightweight pypdf text extraction (low RAM, instant)
    - `docling`: full Docling layout/OCR pipeline
    - `auto`: fast pypdf first, falling back to Docling only when no text is extracted
    """
    if not content:
        raise EmptyDocumentError("Uploaded file is empty.")

    ext = Path(filename or "").suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise UnsupportedFileError(
            f"Unsupported file type '{ext or 'unknown'}'. Supported formats: {supported}."
        )

    if ext in {".txt", ".md"}:
        decoded = _normalize_text(content.decode("utf-8", errors="replace"))
        if not decoded:
            raise EmptyDocumentError("Uploaded text document contains no readable text.")
        return [(1, decoded)], 1

    mode = (parser_mode or settings.pdf_parser or "auto").strip().lower()
    if mode not in VALID_PARSER_MODES:
        mode = "auto"

    if mode == "docling":
        pages, page_count = _parse_pdf_docling(filename, content)
    else:
        try:
            pages, page_count = _parse_pdf_fast(content)
        except Exception as exc:
            if mode == "fast":
                raise DocumentParseError(f"Failed to parse PDF '{filename}': {exc}") from exc
            pages, page_count = [], 0

        if not pages and mode == "auto":
            pages, page_count = _parse_pdf_docling(filename, content)

    if not pages:
        raise EmptyDocumentError(
            f"No extractable text found in '{filename}'. Scanned-only PDFs without text cannot be indexed."
        )

    return pages, page_count


def _find_split_end(text: str, start: int, max_end: int) -> int:
    """Find a natural paragraph, sentence, or whitespace boundary before max_end."""
    min_end = start + max((max_end - start) // 2, 1)
    window = text[min_end:max_end]

    for separator in ("\n\n", ". ", "? ", "! ", ".\n", "?\n", "!\n", "\n", " "):
        idx = window.rfind(separator)
        if idx != -1:
            candidate = min_end + idx + len(separator)
            if candidate > start:
                return candidate
    return max_end


def chunk_pages(
    pages: list[tuple[int, str]],
    chunk_size: int = 750,
    chunk_overlap: int = 120,
) -> list[dict[str, Any]]:
    """Split per-page text into overlapping chunks while preserving page_number and chunk_index."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and less than chunk_size")

    chunks: list[dict[str, Any]] = []
    global_index = 0

    for page_number, raw_text in pages:
        text = _normalize_text(raw_text)
        if not text:
            continue

        text_len = len(text)
        start = 0

        while start < text_len:
            raw_end = min(start + chunk_size, text_len)
            if raw_end < text_len:
                end = _find_split_end(text, start, raw_end)
            else:
                end = raw_end

            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    {
                        "page_number": int(page_number),
                        "chunk_index": global_index,
                        "content": piece,
                    }
                )
                global_index += 1

            if end >= text_len:
                break

            next_start = end - chunk_overlap
            if next_start <= start:
                next_start = end
            elif next_start < end:
                # Snap forward to nearest whitespace if close so overlap avoids mid-word starts
                space_idx = text.find(" ", next_start, end)
                if space_idx != -1 and (space_idx - next_start) <= 25:
                    next_start = space_idx + 1

            while next_start < text_len and text[next_start].isspace():
                next_start += 1

            start = next_start

    return chunks
