"""Tests for page-preserving chunking and Docling PDF parsing."""

from __future__ import annotations

import io
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.parser import (
    EmptyDocumentError,
    UnsupportedFileError,
    chunk_pages,
    parse_document_bytes,
)


def _build_pdf_bytes(page_texts: list[str]) -> bytes:
    """Create a valid multi-page PDF with embedded Type1 Helvetica text streams."""
    writer = PdfWriter()
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )

    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        resources = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_dict})}
        )
        page[NameObject("/Resources")] = resources

        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_data = f"BT\n/F1 12 Tf\n72 720 Td\n({escaped}) Tj\nET\n".encode("latin-1")
        stream_obj = DecodedStreamObject()
        stream_obj.set_data(stream_data)
        page[NameObject("/Contents")] = writer._add_object(stream_obj)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_chunk_pages_preserves_pages_and_indices() -> None:
    pages = [
        (1, "First page concise content."),
        (2, "Second page content. " * 25),
    ]
    chunks = chunk_pages(pages, chunk_size=120, chunk_overlap=25)

    assert len(chunks) >= 3
    assert chunks[0]["page_number"] == 1
    assert chunks[0]["chunk_index"] == 0
    assert all(chunk["page_number"] == 2 for chunk in chunks[1:])
    assert [chunk["chunk_index"] for chunk in chunks] == list(range(len(chunks)))


def test_chunk_pages_overlap_and_boundary_splitting() -> None:
    sentences = [f"Sentence number {idx} explains vector indexing clearly." for idx in range(1, 20)]
    text = " ".join(sentences)
    chunks = chunk_pages([(3, text)], chunk_size=220, chunk_overlap=50)

    assert len(chunks) >= 4
    for first, second in zip(chunks, chunks[1:]):
        assert first["page_number"] == 3
        # End of first chunk should overlap with start of second chunk
        tail_words = first["content"].split()[-3:]
        assert any(word in second["content"] for word in tail_words)


def test_chunk_pages_skips_empty_pages_and_validates_args() -> None:
    assert chunk_pages([(1, "   \n\n  "), (2, "Actual text")]) == [
        {"page_number": 2, "chunk_index": 0, "content": "Actual text"}
    ]

    with pytest.raises(ValueError):
        chunk_pages([(1, "text")], chunk_size=0, chunk_overlap=0)

    with pytest.raises(ValueError):
        chunk_pages([(1, "text")], chunk_size=100, chunk_overlap=100)


def test_parse_document_bytes_text_and_validation() -> None:
    pages, page_count = parse_document_bytes("notes.md", b"# Title\n\nSome markdown content.")
    assert page_count == 1
    assert pages == [(1, "# Title\n\nSome markdown content.")]

    with pytest.raises(EmptyDocumentError):
        parse_document_bytes("empty.pdf", b"")

    with pytest.raises(UnsupportedFileError):
        parse_document_bytes("slides.pptx", b"fake-bytes")


def test_parse_real_multipage_pdf_fast() -> None:
    pdf_bytes = _build_pdf_bytes(
        [
            "Vector-Brain uses pgvector cosine distance on page one.",
            "Groq LPU streams grounded answers on page two.",
        ]
    )
    pages, page_count = parse_document_bytes("study_guide.pdf", pdf_bytes, parser_mode="fast")

    assert page_count == 2
    assert len(pages) == 2
    assert pages[0][0] == 1
    assert pages[1][0] == 2
    assert "pgvector" in pages[0][1]
    assert "Groq" in pages[1][1]


def test_parse_real_multipage_pdf_with_docling() -> None:
    pdf_bytes = _build_pdf_bytes(
        [
            "Vector-Brain uses pgvector cosine distance on page one.",
            "Groq LPU streams grounded answers on page two.",
        ]
    )
    pages, page_count = parse_document_bytes("study_guide.pdf", pdf_bytes, parser_mode="docling")

    assert page_count == 2
    assert len(pages) == 2
    assert pages[0][0] == 1
    assert pages[1][0] == 2
    assert "pgvector" in pages[0][1]
    assert "Groq" in pages[1][1]
