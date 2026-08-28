from __future__ import annotations

from uuid import UUID

from app.config import CHUNK_MAX_WORDS, CHUNK_OVERLAP_WORDS
from app.ingest.parser import PageContent
from app.models import Chunk, SectionType, StandaloneConsolidated


def _chunk_text(
    text: str,
    max_words: int = CHUNK_MAX_WORDS,
    overlap_words: int = CHUNK_OVERLAP_WORDS,
) -> list[str]:
    """Split text into overlapping chunks on paragraph boundaries."""
    if not text.strip():
        return []

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        # No double-newline paragraphs — fall back to single newline
        paragraphs = [p.strip() for p in text.split("\n") if p.strip()]

    chunks: list[str] = []
    current_words: list[str] = []
    current_count = 0

    for para in paragraphs:
        para_words = para.split()
        para_len = len(para_words)

        if current_count + para_len > max_words and current_words:
            # Emit current chunk
            chunks.append(" ".join(current_words))
            # Overlap: take last N words
            overlap = current_words[-overlap_words:] if overlap_words > 0 else []
            current_words = overlap + para_words
            current_count = len(current_words)
        else:
            current_words.extend(para_words)
            current_count += para_len

    if current_words:
        chunks.append(" ".join(current_words))

    return chunks


def _has_numbers(text: str) -> bool:
    """Check if text contains numeric patterns (financial figures, ratios)."""
    return bool(r"\d" in text or any(c.isdigit() for c in text))


def chunk_pages(
    pages: list[PageContent],
    document_id: UUID,
) -> list[Chunk]:
    """Convert parsed pages into Chunk objects with overlap.

    Tables are kept as atomic chunks (never split).
    Text paragraphs are split with overlap, preserving financial context.
    """
    chunks: list[Chunk] = []

    for page in pages:
        # 1. Tables → atomic chunks
        for table_md in page.tables_markdown:
            chunks.append(Chunk(
                document_id=document_id,
                page_number=page.page_number,
                section_type=page.section_type,
                text=table_md,
                table_flag=True,
                standalone_consolidated=page.standalone_consolidated,
            ))

        # 2. Text → overlapping chunks
        if page.text.strip():
            text_chunks = _chunk_text(page.text)
            for text_chunk in text_chunks:
                chunks.append(Chunk(
                    document_id=document_id,
                    page_number=page.page_number,
                    section_type=page.section_type,
                    text=text_chunk,
                    table_flag=False,
                    standalone_consolidated=page.standalone_consolidated,
                ))

    return chunks
