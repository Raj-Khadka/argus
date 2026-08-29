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
    from app.observability.tracer import trace_span

    with trace_span(
        "ingest.ingest_document",
        {"document_id": str(document.id), "filename": document.filename},
    ) as root_meta:
        try:
            # ── Stage 1: Validate ─────────────────────────────────────────────
            with trace_span("ingest.validate", {"file": str(pdf_path)}) as span_meta:
                is_valid, error_msg = validate_pdf(pdf_path)
                span_meta["is_valid"] = is_valid
                if error_msg:
                    span_meta["error_msg"] = error_msg[:300]
                if not is_valid:
                    document.status = DocumentStatus.ERROR
                    document.error_message = error_msg
                    raise IngestionError(error_msg, document)

            # Store file size
            document.file_size_bytes = pdf_path.stat().st_size
            root_meta["file_size_bytes"] = document.file_size_bytes

            # Copy to raw storage
            with trace_span("ingest.save_raw", {"document_id": str(document.id)}) as span_meta:
                raw_path = save_raw(pdf_path, str(document.id))
                span_meta["raw_path"] = str(raw_path)
                logger.info("Saved raw PDF: %s", raw_path)

            # ── Stage 2: Parse ────────────────────────────────────────────────
            document.status = DocumentStatus.PARSING
            with trace_span("ingest.parse", {"raw_path": str(raw_path)}) as span_meta:
                pages = parse_pdf(str(raw_path))
                document.total_pages = len(pages)
                span_meta["total_pages"] = len(pages)
                span_meta["total_words"] = sum(p.word_count for p in pages)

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
            with trace_span("ingest.chunk", {"total_pages": len(pages)}) as span_meta:
                chunks = chunk_pages(pages, document.id)
                document.chunk_count = len(chunks)
                span_meta["chunk_count"] = len(chunks)
                logger.info(
                    "Chunked %d pages into %d chunks (doc=%s)",
                    len(pages), len(chunks), document.id,
                )

            # ── Stage 5: Embed ────────────────────────────────────────────────
            document.status = DocumentStatus.INDEXING
            with trace_span("ingest.embed", {"chunk_count": len(chunks)}) as span_meta:
                texts = [c.text for c in chunks]
                embedder = get_embedder()
                from app.config import EMBEDDING_DIM, EMBEDDING_PROVIDER

                span_meta["embedding_provider"] = EMBEDDING_PROVIDER
                span_meta["embedding_dim"] = EMBEDDING_DIM
                embeddings = embedder.embed(texts)
                span_meta["embeddings"] = len(embeddings)
                span_meta["dim"] = embeddings.shape[1]
                logger.info("Generated %d embeddings (dim=%d)", len(embeddings), embeddings.shape[1])

            # ── Stage 6: Index write ──────────────────────────────────────────
            with trace_span("ingest.index_write", {"chunk_count": len(chunks)}) as span_meta:
                client = get_qdrant_client()
                from app.config import QDRANT_COLLECTION

                span_meta["qdrant_collection"] = QDRANT_COLLECTION
                ensure_collection(client)
                write_vectors(client, chunks, embeddings)
                build_bm25_index(chunks)
                span_meta["vectors_written"] = len(chunks)

            # ── Done ──────────────────────────────────────────────────────────
            document.status = DocumentStatus.READY
            logger.info("Ingestion complete: %s (%d chunks)", document.filename, len(chunks))
            root_meta["total_pages"] = document.total_pages
            root_meta["chunk_count"] = document.chunk_count
            root_meta["status"] = document.status.value
            return document

        except IngestionError:
            root_meta["status"] = "error"
            root_meta["error"] = document.error_message[:500] if document.error_message else "IngestionError"
            raise
        except Exception as e:
            document.status = DocumentStatus.ERROR
            document.error_message = str(e)
            logger.error("Ingestion failed for %s: %s", document.filename, e)
            root_meta["status"] = "error"
            root_meta["error"] = str(e)[:500]
            raise IngestionError(str(e), document) from e
