from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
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
    from app.observability.tracer import get_request_id, trace_span

    t0 = time.perf_counter()
    # Use trace_span as context manager for api-level latency (sync def, but with covers whole request)
    with trace_span("api.post_query", {"document_id": str(req.document_id)[:8], "query_preview": (req.question or "")[:60]}) as span_meta:
        # ── Validate question non-empty (400) ───────────────────────────────
        question = (req.question or "").strip()
        if not question:
            span_meta["status"] = "400"
            raise HTTPException(status_code=400, detail="question must be non-empty")

        # ── Validate document_id exists (404) ───────────────────────────────
        # UUID shape already validated by Pydantic (422 if malformed). For any
        # string that Pydantic accepted as UUID, check existence via raw/BM25/Qdrant.
        # Use indexer.document_exists which checks RAW_DIR, BM25 sidecar, and Qdrant count.
        doc_id_str = str(req.document_id)
        exists = document_exists(doc_id_str)
        if not exists:
            logger.info("POST /query 404 document not found: %s", doc_id_str)
            span_meta["status"] = "404"
            raise HTTPException(status_code=404, detail=f"document {doc_id_str} not found — ingest first")

        # ── Orchestrate ─────────────────────────────────────────────────────
        # Delegate to orchestration/service.py (sequential parts, per-part retry, status derivation)
        from app.orchestration.service import query_document

        try:
            cell = query_document(document_id=doc_id_str, question=question)
        except ValueError as e:
            # Invalid document_id shape (should have been caught earlier, but handle defensively)
            span_meta["status"] = "400"
            span_meta["error"] = str(e)[:300]
            raise HTTPException(status_code=400, detail=str(e)) from e
        except HTTPException:
            raise
        except Exception as e:
            # Unexpected orchestration failure — return 500 with context.
            # Per-part infra errors are already mapped to Cell status ERROR inside
            # query_document, so reaching here means the orchestration itself crashed
            # (e.g. splitter + generate both failed catastrophically).
            logger.error("POST /query orchestration failed doc=%s: %s", doc_id_str, e, exc_info=True)
            span_meta["status"] = "500"
            span_meta["error"] = f"{type(e).__name__}: {e}"[:300]
            raise HTTPException(status_code=500, detail=f"query failed: {type(e).__name__}: {e}") from e

        latency_ms = (time.perf_counter() - t0) * 1000.0
        span_meta["status"] = cell.status.value
        span_meta["parts"] = len(cell.parts)
        span_meta["latency_ms"] = round(latency_ms, 2)

        logger.info(
            "POST /query done doc=%s question=%r parts=%d status=%s",
            doc_id_str[:8],
            question[:60],
            len(cell.parts),
            cell.status.value,
        )

        # ── Per-query eval-score log (FR-41) — passive, queryable JSONL ──────────
        # Must not affect response schema (models.py untouched). Log confidence/faithfulness/citations
        # alongside trace, with request_id/cell_id correlation.
        try:
            from app.observability.store import append_query_log

            request_id = get_request_id()
            # Collect per-part eval signals
            confidences = [p.confidence.value if hasattr(p.confidence, "value") else str(p.confidence) for p in cell.parts]
            faithfulness_scores = [p.faithfulness_score for p in cell.parts]
            citation_counts = [len(p.citations) for p in cell.parts]
            # Aggregate: use first part for single-part; for multi-part include lists and means where meaningful
            faith_values = [s for s in faithfulness_scores if s is not None]
            mean_faith = (sum(faith_values) / len(faith_values)) if faith_values else None
            total_citations = sum(citation_counts)
            # Determine overall confidence: if all blocked -> blocked, else highest priority (high > medium > low > blocked)
            # For reporting, emit confidences list and overall cell status
            query_record = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "request_id": request_id,
                "cell_id": str(cell.cell_id),
                "document_id": str(cell.document_id),
                "question_id": str(cell.question_id),
                "question": question[:2000],
                "question_preview": question[:80],
                "status": cell.status.value,
                "parts": len(cell.parts),
                "confidences": confidences,
                "confidence": confidences[0] if len(confidences) == 1 else "|".join(confidences),
                "faithfulness_scores": faithfulness_scores,
                "faithfulness_score": faithfulness_scores[0] if len(faithfulness_scores) == 1 else mean_faith,
                "citation_counts": citation_counts,
                "citation_count": citation_counts[0] if len(citation_counts) == 1 else total_citations,
                "total_citation_count": total_citations,
                "top_score": None,  # retrieval top_score not in Cell; available in spans.jsonl retrieval spans
                "total_latency_ms": round(latency_ms, 2),
                # token totals are per-span (generation.llm); queries.jsonl stores eval scores, tokens aggregated via spans
            }
            # Try to fill top_score from recent spans if available? Not required — leave None and rely on spans.
            append_query_log(query_record)
        except Exception as e:
            logger.warning("Failed to append query log: %s", e)

        return cell
