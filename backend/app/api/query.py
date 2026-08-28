from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ingest.indexer import document_exists
from app.models import Cell

logger = logging.getLogger(__name__)

router = APIRouter(tags=["query"])


class QueryRequest(BaseModel):
    """Request body for POST /query — mirrors app.models.Query but with explicit validation.

    Using a local schema (instead of importing Query directly) allows a custom
    description for OpenAPI while keeping field names identical to the spec.
    """

    document_id: UUID = Field(..., description="UUID of the ingested document")
    question: str = Field(..., description="Natural-language question, may be multi-part")


class QueryResponse(Cell):
    """Response is Cell directly per Phase 4 req 1 — no parallel redefinition."""
    pass


@router.post("/query", response_model=Cell, summary="Query orchestration — retrieval + generation per row×column cell")
def post_query(req: QueryRequest) -> Cell:
    """Run Phases 2–3 end-to-end for a given document × question cell.

    - Validates document_id exists (404) and question non-empty (400)
    - Splits multi-part questions via Groq with single-part fallback
    - Resolves each part sequentially via `generate()` (retrieval → prompt → LLM
      → citations → faithfulness → confidence)
    - Derives cell-level status (done / blocked / error) via documented rule

    Returns a `Cell` with `parts[]` (one entry even for single-part questions)
    and `status` per the cell-level derivation rule. Per-part
    "not enough information" does not block the whole cell (mixed → done);
    only all-blocked → blocked; any part errored → error.

    Rate-limit handling: Groq 429 is retried with backoff at both the LLM
    call layer (`generation/llm.py`) and request layer (`orchestration/service.py`);
    if exhausted, the part returns `status=error` with a clear rate-limit message,
    never a silent blocked/low-confidence that looks like a real answer.
    """
    # ── Validate question non-empty (400) ───────────────────────────────
    question = (req.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must be non-empty")

    # ── Validate document_id exists (404) ───────────────────────────────
    # UUID shape already validated by Pydantic (422 if malformed). For any
    # string that Pydantic accepted as UUID, check existence via raw/BM25/Qdrant.
    # Use indexer.document_exists which checks RAW_DIR, BM25 sidecar, and Qdrant count.
    doc_id_str = str(req.document_id)
    exists = document_exists(doc_id_str)
    if not exists:
        logger.info("POST /query 404 document not found: %s", doc_id_str)
        raise HTTPException(status_code=404, detail=f"document {doc_id_str} not found — ingest first")

    # ── Orchestrate ─────────────────────────────────────────────────────
    # Delegate to orchestration/service.py (sequential parts, per-part retry, status derivation)
    from app.orchestration.service import query_document

    try:
        cell = query_document(document_id=doc_id_str, question=question)
    except ValueError as e:
        # Invalid document_id shape (should have been caught earlier, but handle defensively)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        # Unexpected orchestration failure — return 500 with context.
        # Per-part infra errors are already mapped to Cell status ERROR inside
        # query_document, so reaching here means the orchestration itself crashed
        # (e.g. splitter + generate both failed catastrophically).
        logger.error("POST /query orchestration failed doc=%s: %s", doc_id_str, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"query failed: {type(e).__name__}: {e}") from e

    logger.info(
        "POST /query done doc=%s question=%r parts=%d status=%s",
        doc_id_str[:8],
        question[:60],
        len(cell.parts),
        cell.status.value,
    )
    return cell
