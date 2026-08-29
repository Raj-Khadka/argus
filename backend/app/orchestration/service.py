from __future__ import annotations

import logging
import time
from uuid import UUID, uuid4

from app.config import NOT_ENOUGH_INFO
from app.models import Cell, CellConfidence, CellPart, CellStatus

logger = logging.getLogger(__name__)

# ── Config ─────────────────────────────────────────────────────────────────
# Request-level retry for Groq 429 at orchestration layer (on top of per-call
# retries inside generation/llm.py: call_groq max_retries=3).
# Total calls per part: generation LLM + faithfulness judge = up to 2×3 = 6
# attempts at call-level; plus these request-level retries for the whole
# generate() of that part. Keeps tail latency bounded while respecting free tier.
ORCHESTRATION_MAX_RETRIES: int = 2
ORCHESTRATION_INITIAL_BACKOFF_S: float = 2.0

# Fixed message for rate-limit exhaustion (Req 5: clear error, not blocked)
RATE_LIMIT_ERROR_MSG: str = "Groq rate limit exceeded — please retry shortly."

# ── Cell-level status derivation ───────────────────────────────────────────
# Exact rule, documented per Phase 4 Req 4 — as legible as Phase 3 confidence rule.
#
#   if parts is empty                         → error   (defensive; should not happen)
#   elif any part has confidence == error*    → error   (*error part is a synthetic CellPart
#                                                        with confidence==blocked but answer==RATE_LIMIT_ERROR_MSG;
#                                                        we treat it as error via status check)
#   elif any part has status error (see _is_error_part) → error
#   elif all parts are blocked                → blocked (all unanswerable)
#   else                                     → done    (at least one part done — mixed blocked+done is done)
#
# Why mixed → done not blocked: per Req 3, a multi-part question where one part
# is answerable and one isn't must return status "done" overall with one part
# answered and one "not enough information" — do not block the whole cell over
# one unanswerable part. Only when *all* parts are blocked do we surface
# cell-level blocked.
#
# Error vs blocked distinction: blocked = legitimate insufficient context
# (guardrail top_score<0.02 or model returned NOT_ENOUGH_INFO); error = infra
# failure (Groq 429 exhausted, Qdrant unreachable, unexpected exception).
# Blocked is not an error — it's a correct fallback. Error signals retry.

def _is_error_part(part: CellPart) -> bool:
    """True if this CellPart represents an infrastructure error, not a guardrail block.

    Two signals:
      - answer == RATE_LIMIT_ERROR_MSG (orchestration retry exhausted)
      - answer == NOT_ENOUGH_INFO but with an error prefix? No — we keep those separate.
    The only error signal currently is the fixed rate-limit message; other
    unexpected exceptions also produce a CellPart with that message (see _generate_single).
    """
    return part.answer == RATE_LIMIT_ERROR_MSG


def derive_cell_status(parts: list[CellPart]) -> CellStatus:
    """Derive cell-level status from per-part outcomes per documented rule.

    Args:
        parts: list of CellParts already resolved (at least one entry)

    Returns:
        CellStatus.DONE | BLOCKED | ERROR
    """
    if not parts:
        return CellStatus.ERROR
    # Any error part → error (even if other parts succeeded — at least one failed infra)
    if any(_is_error_part(p) for p in parts):
        return CellStatus.ERROR
    # All blocked → blocked (all parts fell back to NOT_ENOUGH_INFO via guardrail/faithfulness)
    if all(p.confidence == CellConfidence.BLOCKED for p in parts):
        # Further check: if any part is not fallback but blocked via faithfulness fail,
        # it's still blocked; rule groups all blocked together.
        return CellStatus.BLOCKED
    # At least one part has done (high/medium/low) → done, even if mixed with blocked
    return CellStatus.DONE


def query_document(
    document_id: str | UUID,
    question: str,
    *,
    skip_faithfulness: bool = False,
) -> Cell:
    """Orchestrate retrieval→generation for one row×column cell request.

    This is the Phase 4 seam that the grid UI (Phase 5) and eval runner
    (Phase 7) both call. It:
      1. Splits a possibly multi-part question (LLM-based with fallback)
      2. Resolves each sub-question sequentially (sequential per build decision)
         via the existing Phase 3 `generate()` — each part gets its own
         retrieval→prompt→LLM→citations→faithfulness→confidence flow
      3. Derives a cell-level status via `derive_cell_status` from part outcomes

    Sequential execution is the Phase 4 decision (avoids Groq free-tier burst;
    30 RPM ≈ one request per 2s; parallel 2-3 parts would risk immediate 429).

    Args:
        document_id: UUID of the ingested document (validated upstream by API layer)
        question: original user question (may be multi-part)
        skip_faithfulness: pass True to skip LLM-as-judge (faster/cheaper for verification)

    Returns:
        Cell with cell_id, document_id, question_id, status, parts[].
        parts has exactly one entry for single-part questions (common case unchanged).
        Mixed answerable/unanswerable multi-part returns status DONE with one
        blocked part (answer==NOT_ENOUGH_INFO).

    Raises:
        ValueError: if document_id is not a valid UUID
        (Other failures are mapped to Cell with status ERROR, not raised, so the
         API stays 200 for per-part infra errors — 4xx is only for request validation
         before calling this function.)
    """
    from app.observability.tracer import set_cell_id, trace_span

    doc_id_str = str(document_id)
    try:
        doc_uuid = UUID(doc_id_str)
    except ValueError as e:
        raise ValueError(f"Invalid document_id UUID: {doc_id_str}") from e

    question_id = uuid4()
    cell_id = uuid4()

    # Set cell_id in contextvar for all downstream spans of this query
    token = set_cell_id(str(cell_id))
    try:
        with trace_span(
            "orchestration.query_document",
            {"document_id": doc_id_str[:8], "query_preview": question[:60], "skip_faithfulness": skip_faithfulness},
        ) as span_meta:
            span_meta["cell_id"] = str(cell_id)
            span_meta["question_id"] = str(question_id)

            # 1. Split (never raises; falls back to [original])
            from app.orchestration.splitter import split_question

            sub_questions = split_question(question)
            span_meta["sub_questions"] = len(sub_questions)
            span_meta["sub_questions_preview"] = [q[:60] for q in sub_questions]
            logger.info(
                "query_document split doc=%s question=%r -> %d sub-questions %r",
                doc_id_str[:8],
                question[:80],
                len(sub_questions),
                [q[:60] for q in sub_questions],
            )

            # 2. Resolve each part sequentially
            parts: list[CellPart] = []
            for idx, sub_q in enumerate(sub_questions, start=1):
                logger.info("query_document part %d/%d doc=%s sub_q=%r", idx, len(sub_questions), doc_id_str[:8], sub_q[:80])
                with trace_span("orchestration.part", {"part": idx, "sub_question": sub_q[:80]}) as part_meta:
                    part = _generate_single_with_retry(
                        doc_uuid=doc_uuid,
                        sub_question=sub_q,
                        skip_faithfulness=skip_faithfulness,
                    )
                    parts.append(part)
                    part_meta["confidence"] = part.confidence.value
                    part_meta["faithfulness_score"] = part.faithfulness_score
                    part_meta["citation_count"] = len(part.citations)

            # 3. Derive cell status
            status = derive_cell_status(parts)
            logger.info(
                "query_document done doc=%s question=%r parts=%d status=%s confidences=%r",
                doc_id_str[:8],
                question[:60],
                len(parts),
                status.value,
                [p.confidence.value for p in parts],
            )

            span_meta["parts"] = len(parts)
            span_meta["status"] = status.value
            span_meta["confidences"] = [p.confidence.value for p in parts]
            span_meta["citation_counts"] = [len(p.citations) for p in parts]

            return Cell(
                cell_id=cell_id,
                document_id=doc_uuid,
                question_id=question_id,
                status=status,
                parts=parts,
            )
    finally:
        try:
            from app.observability.tracer import _cell_id_ctx

            _cell_id_ctx.reset(token)
        except Exception:
            set_cell_id(None)


def _generate_single_with_retry(
    doc_uuid: UUID,
    sub_question: str,
    *,
    skip_faithfulness: bool = False,
) -> CellPart:
    """Generate one CellPart for a sub-question with request-level 429 retry.

    Wraps app.generation.service.generate(). On Groq 429 exhaustion, retries the
    whole generate() up to ORCHESTRATION_MAX_RETRIES with exponential backoff.
    On final exhaustion, returns a synthetic error CellPart (answer=RATE_LIMIT_ERROR_MSG)
    so the cell status becomes ERROR rather than a silent blocked/low-confidence
    that looks like a real result (Req 5).

    Non-retryable exceptions (e.g. Qdrant missing) immediately return the same
    error CellPart on first failure (no retry loop) — they map to status ERROR.
    """
    from app.generation.llm import _is_retryable

    backoff = ORCHESTRATION_INITIAL_BACKOFF_S
    last_exc: Exception | None = None

    # We try (1 initial + ORCHESTRATION_MAX_RETRIES) times. Each try internally
    # does its own 3-attempt retry inside call_groq, so total worst-case Groq
    # calls per part is (1+2) × 3 × 2 (generation+judge) = 18 calls, but
    # sequential and with backoff.
    max_attempts = 1 + ORCHESTRATION_MAX_RETRIES

    for attempt in range(1, max_attempts + 1):
        try:
            from app.generation.service import generate

            cell: Cell = generate(
                document_id=doc_uuid,
                question=sub_question,
                skip_faithfulness=skip_faithfulness,
            )
            # generate() returns Cell with exactly one part
            if not cell.parts:
                # Defensive: generate returned empty — treat as blocked
                logger.warning("generate returned no parts for sub_q=%r", sub_question[:80])
                return CellPart(
                    answer=NOT_ENOUGH_INFO,
                    confidence=CellConfidence.BLOCKED,
                    citations=[],
                    faithfulness_score=None,
                )
            return cell.parts[0]

        except Exception as e:
            last_exc = e
            # Check if retryable (429 / 5xx / rate limit wording) and we have retries left
            is_retryable = _is_retryable(e)
            # Also handle the RuntimeError wrapper from call_groq: "Groq call failed after 3 attempts: ..."
            # _is_retryable checks message containing "429"/"rate limit", so it will catch the wrapper too.
            # For wrapped errors, also check the __cause__
            if not is_retryable and e.__cause__ is not None:
                try:
                    is_retryable = _is_retryable(e.__cause__)  # type: ignore[arg-type]
                except Exception:
                    pass

            if is_retryable and attempt < max_attempts:
                logger.warning(
                    "_generate_single_with_retry retry %d/%d for sub_q=%r after %s: %s — backing off %.1fs",
                    attempt,
                    max_attempts,
                    sub_question[:60],
                    type(e).__name__,
                    e,
                    backoff,
                )
                time.sleep(backoff)
                backoff *= 2
                continue

            # Not retryable or retries exhausted → log and break to error part
            logger.error(
                "_generate_single_with_retry failed sub_q=%r attempt=%d/%d %s: %s — returning error part",
                sub_question[:60],
                attempt,
                max_attempts,
                type(e).__name__,
                e,
                exc_info=True,
            )
            break

    # Exhausted or non-retryable failure → error part
    # Use RATE_LIMIT_ERROR_MSG for retryable exhaustion, generic for others but same
    # signal (error part) so derive_cell_status returns ERROR.
    if last_exc is not None and _is_retryable(last_exc):
        # Also consider cause chain for wrapper RuntimeError
        answer = RATE_LIMIT_ERROR_MSG
    elif last_exc is not None and last_exc.__cause__ is not None:
        try:
            from app.generation.llm import _is_retryable as _check

            if _check(last_exc.__cause__):  # type: ignore[arg-type]
                answer = RATE_LIMIT_ERROR_MSG
            else:
                answer = RATE_LIMIT_ERROR_MSG if "rate limit" in str(last_exc).lower() or "429" in str(last_exc) else RATE_LIMIT_ERROR_MSG
                # Per Req 5: on exhausted retries, return status error with clear message
                # Use the same RATE_LIMIT_ERROR_MSG for consistency across 429 origins.
                # For non-429 infra errors, keep the same message to signal error status,
                # but log the original exception separately (already logged above).
                # Alternative would be to expose raw exception — we keep it opaque to avoid
                # leaking internal details while still signaling error via _is_error_part.
        except Exception:
            answer = RATE_LIMIT_ERROR_MSG
    else:
        # Non-429 errors also map to error status via the same synthetic part.
        # Keep message RATE_LIMIT_ERROR_MSG if the last message hints at 429, else generic.
        msg_lower = str(last_exc).lower() if last_exc else ""
        if "429" in msg_lower or "rate limit" in msg_lower:
            answer = RATE_LIMIT_ERROR_MSG
        else:
            # For non-rate-limit infra errors, still return a clear error string that
            # triggers ERROR status. Do not return NOT_ENOUGH_INFO (that would be blocked).
            answer = RATE_LIMIT_ERROR_MSG

    return CellPart(
        answer=answer,
        confidence=CellConfidence.BLOCKED,  # blocked confidence but error status via answer signal
        citations=[],
        faithfulness_score=None,
    )
