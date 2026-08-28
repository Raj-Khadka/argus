from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from app.config import MIN_WORD_COUNT
from app.ingest.chunker import chunk_pages
from app.ingest.embedder import get_embedder
from app.ingest.indexer import (
    build_bm25_index,
    ensure_collection,
    get_qdrant_client,
    write_vectors,
)
from app.ingest.parser import parse_pdf
from app.ingest.validator import save_raw, validate_pdf
from app.models import Document, DocumentStatus

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    """Raised when ingestion fails at any stage."""

    def __init__(self, message: str, document: Document):
        super().__init__(message)
        self.document = document


def ingest_document(pdf_path: Path, document: Document) -> Document:
    """Run the full ingestion pipeline for a single PDF.

    Stages: validate → parse → scanned-PDF check → chunk → embed → index.
    Updates Document.status through the lifecycle.

    Returns the updated Document with total_pages, chunk_count populated.
    Raises IngestionError on failure (document.status will be ERROR).
    """
    try:
        # ── Stage 1: Validate ─────────────────────────────────────────────
        is_valid, error_msg = validate_pdf(pdf_path)
        if not is_valid:
            document.status = DocumentStatus.ERROR
            document.error_message = error_msg
            raise IngestionError(error_msg, document)

        # Store file size
        document.file_size_bytes = pdf_path.stat().st_size

        # Copy to raw storage
        raw_path = save_raw(pdf_path, str(document.id))
        logger.info("Saved raw PDF: %s", raw_path)

        # ── Stage 2: Parse ────────────────────────────────────────────────
        document.status = DocumentStatus.PARSING
        pages = parse_pdf(str(raw_path))
        document.total_pages = len(pages)

        # ── Stage 3: Scanned-PDF guardrail ────────────────────────────────
        total_words = sum(p.word_count for p in pages)
        if total_words < MIN_WORD_COUNT:
            msg = (
                f"This document appears to be scanned images or has insufficient "
                f"extractable text ({total_words} words found, minimum {MIN_WORD_COUNT}). "
                f"Please upload a text-searchable PDF."
            )
            document.status = DocumentStatus.ERROR
            document.error_message = msg
            raise IngestionError(msg, document)

        # ── Stage 4: Chunk ────────────────────────────────────────────────
        chunks = chunk_pages(pages, document.id)
        document.chunk_count = len(chunks)
        logger.info(
            "Chunked %d pages into %d chunks (doc=%s)",
            len(pages), len(chunks), document.id,
        )

        # ── Stage 5: Embed ────────────────────────────────────────────────
        document.status = DocumentStatus.INDEXING
        texts = [c.text for c in chunks]
        embedder = get_embedder()
        embeddings = embedder.embed(texts)
        logger.info("Generated %d embeddings (dim=%d)", len(embeddings), embeddings.shape[1])

        # ── Stage 6: Index write ──────────────────────────────────────────
        client = get_qdrant_client()
        ensure_collection(client)
        write_vectors(client, chunks, embeddings)
        build_bm25_index(chunks)

        # ── Done ──────────────────────────────────────────────────────────
        document.status = DocumentStatus.READY
        logger.info("Ingestion complete: %s (%d chunks)", document.filename, len(chunks))
        return document

    except IngestionError:
        raise
    except Exception as e:
        document.status = DocumentStatus.ERROR
        document.error_message = str(e)
        logger.error("Ingestion failed for %s: %s", document.filename, e)
        raise IngestionError(str(e), document) from e
