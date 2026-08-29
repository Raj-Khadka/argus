from __future__ import annotations

import logging
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from app.config import (
    NOT_ENOUGH_INFO,
    RETRIEVAL_LOW_SCORE_THRESHOLD,
    RETRIEVAL_FINAL_TOP_N,
)
from app.generation.citations import extract_citations
from app.generation.confidence import DEFAULT_RULE, compute_confidence
from app.generation.faithfulness import FaithfulnessResult, check_faithfulness
from app.generation.prompt import build_prompt
from app.models import Cell, CellConfidence, CellPart, CellStatus, Chunk
from app.retrieval.service import RetrievalResult, retrieve

logger = logging.getLogger(__name__)


@dataclass
class GenerationResult:
    """Internal result before mapping to Cell schema.

    answer: final answer text (may be NOT_ENOUGH_INFO)
    confidence: one of high/medium/low/blocked
    citations: mapped citations (empty if fallback or no markers)
    faithfulness: raw faithfulness result (or None if no LLM was called, e.g. guardrail)
    guardrail_triggered: True if generation was skipped due to low top_score
    top_score: retrieval top_score that was evaluated
    """

    answer: str
    confidence: CellConfidence
    citations: list = field(default_factory=list)
    faithfulness: FaithfulnessResult | None = None
    guardrail_triggered: bool = False
    top_score: float | None = None

    @property
    def faithfulness_score(self) -> float | None:
        return self.faithfulness.faithfulness_score if self.faithfulness else None


def _to_cell(result: GenerationResult, document_id: UUID, question_id: UUID) -> Cell:
    """Map GenerationResult -> Cell (Phase 4 contract: single-element parts list)."""
    part = CellPart(
        answer=result.answer,
        confidence=result.confidence,
        citations=result.citations,
        faithfulness_score=result.faithfulness_score,
    )
    status = CellStatus.DONE if result.confidence != CellConfidence.BLOCKED else CellStatus.BLOCKED
    # BLOCKED still means "done but blocked" per spec; keep status=BLOCKED distinct for UI badge
    return Cell(
        document_id=document_id,
        question_id=question_id,
        status=status,
        parts=[part],
    )


def generate_from_chunks(
    question: str,
    chunks: list[Chunk],
    top_score: float | None,
    document_id: UUID | None = None,
    question_id: UUID | None = None,
    skip_faithfulness: bool = False,
) -> Cell:
    """Core generation from an already-retrieved chunk list (no retrieval call).

    This is the testable seam: pass a RetrievalResult's chunks directly.
    Production callers should use `generate()` which does retrieval + this.

    Args:
        question: question text
        chunks: top chunks (will be truncated to 5 for prompt)
        top_score: fused top score for guardrail + confidence
        document_id, question_id: for Cell construction (UUIDs; generated if not provided)
        skip_faithfulness: if True, skip the LLM-as-judge check (for cheap tests / fallback verification)

    Returns:
        Cell with single-element parts list per Phase 4 contract.
    """
    from app.observability.tracer import trace_span

    with trace_span(
        "generation.generate_from_chunks",
        {"top_score": top_score, "chunk_count": len(chunks), "query_preview": question[:60], "skip_faithfulness": skip_faithfulness},
    ) as span_meta:
        # Generate IDs if not provided (so caller can just get a Cell)
        doc_id = document_id or uuid4()
        q_id = question_id or uuid4()

        # ── 1. Low-score guardrail (before any LLM call) ─────────────────────
        if top_score is None or top_score < RETRIEVAL_LOW_SCORE_THRESHOLD:
            logger.info(
                "generation_guardrail_triggered question=%r top_score=%s threshold=%s — skipping LLM",
                question[:80],
                top_score,
                RETRIEVAL_LOW_SCORE_THRESHOLD,
            )
            span_meta["guardrail_triggered"] = True
            span_meta["confidence"] = CellConfidence.BLOCKED.value
            result = GenerationResult(
                answer=NOT_ENOUGH_INFO,
                confidence=CellConfidence.BLOCKED,
                citations=[],
                faithfulness=None,
                guardrail_triggered=True,
                top_score=top_score,
            )
            return _to_cell(result, doc_id, q_id)

        # ── 2. Build context-only prompt (top-5) ──────────────────────────────
        system_prompt, user_prompt = build_prompt(question, chunks[:RETRIEVAL_FINAL_TOP_N])

        # ── 3. LLM call (Groq) ────────────────────────────────────────────────
        from app.generation.llm import call_groq

        try:
            answer = call_groq(system_prompt, user_prompt)
        except Exception as e:
            # Phase 4 fix: retryable errors (Groq 429 / transient 5xx) must NOT be
            # swallowed as BLOCKED — orchestration layer needs to distinguish
            # infra failure (→ cell status ERROR) from legitimate insufficient
            # context (→ BLOCKED with NOT_ENOUGH_INFO). Without this, a rate-limit
            # would look like a real blocked answer. Non-retryable LLM errors (e.g.
            # auth, bad request) still map to BLOCKED per original Phase 3 behavior.
            _is_retryable_flag = False
            try:
                from app.generation.llm import _is_retryable as _check_retryable

                _is_retryable_flag = _check_retryable(e)
                if not _is_retryable_flag and e.__cause__ is not None:
                    try:
                        _is_retryable_flag = _check_retryable(e.__cause__)  # type: ignore[arg-type]
                    except Exception:
                        pass
            except Exception as _check_err:
                logger.debug("retryable check failed: %s", _check_err)
            if _is_retryable_flag:
                logger.error(
                    "generation LLM call failed with retryable error (Groq 429/5xx), propagating for orchestration retry: %s",
                    e,
                    exc_info=True,
                )
                span_meta["error"] = f"retryable: {type(e).__name__}: {e}"[:300]
                span_meta["guardrail_triggered"] = False
                raise
            logger.error("generation LLM call failed: %s", e, exc_info=True)
            span_meta["error"] = f"{type(e).__name__}: {e}"[:300]
            span_meta["guardrail_triggered"] = False
            result = GenerationResult(
                answer=NOT_ENOUGH_INFO,
                confidence=CellConfidence.BLOCKED,
                citations=[],
                faithfulness=None,
                guardrail_triggered=False,
                top_score=top_score,
            )
            # Keep status BLOCKED but also surface error via answer? Spec says return fixed string on failure.
            span_meta["confidence"] = CellConfidence.BLOCKED.value
            return _to_cell(result, doc_id, q_id)

        # The model may return the fixed fallback string (correct behavior if context insufficient)
        is_fallback = answer.strip().lower() == NOT_ENOUGH_INFO.lower()
        span_meta["is_fallback"] = is_fallback

        # ── 4. Citation mapping ───────────────────────────────────────────────
        # Same chunk list used for generation (top-5 truncated)
        top_for_citations = chunks[:RETRIEVAL_FINAL_TOP_N]
        citations = extract_citations(answer, top_for_citations) if not is_fallback else []

        # ── 5. Faithfulness check (against same top-5) ───────────────────────
        faithfulness: FaithfulnessResult | None = None
        if not skip_faithfulness:
            faithfulness = check_faithfulness(answer, top_for_citations)
        else:
            # Skipped path: treat fallback as faithful, else medium confidence placeholder
            if is_fallback:
                faithfulness = FaithfulnessResult(
                    faithfulness_score=1.0, passed=True, reason="skipped — fallback string", raw_judge_output=""
                )
            else:
                # No judge — leave None and let confidence fall through to medium/low
                faithfulness = None

        # ── 6. Confidence scoring ─────────────────────────────────────────────
        # Faithfulness None + fallback => blocked; else derive from faithfulness if present
        if is_fallback:
            confidence = CellConfidence.BLOCKED
        else:
            confidence = compute_confidence(
                top_score=top_score,
                faithfulness_score=faithfulness.faithfulness_score if faithfulness else None,
                faithfulness_passed=faithfulness.passed if faithfulness else None,
                answer=answer,
            )

        result = GenerationResult(
            answer=answer,
            confidence=confidence,
            citations=citations,
            faithfulness=faithfulness,
            guardrail_triggered=False,
            top_score=top_score,
        )
        logger.info(
            "generation done question=%r answer_preview=%r confidence=%s faithfulness=%.2f top_score=%s citations=%d guardrail=%s",
            question[:80],
            answer[:120],
            confidence.value,
            faithfulness.faithfulness_score if faithfulness else -1,
            top_score,
            len(citations),
            False,
        )
        span_meta["confidence"] = confidence.value
        span_meta["faithfulness_score"] = faithfulness.faithfulness_score if faithfulness else None
        span_meta["citation_count"] = len(citations)
        span_meta["guardrail_triggered"] = False
        return _to_cell(result, doc_id, q_id)


def generate(
    document_id: str | UUID,
    question: str,
    top_k_dense: int | None = None,
    top_k_sparse: int | None = None,
    top_n: int | None = None,
    skip_faithfulness: bool = False,
) -> Cell:
    """Orchestrate retrieval + generation for a single document + question.

    This is the user-facing orchestrator (used by Phase 4 query API and by
    tests/verification against the sample doc). Wraps `retrieve()` then
    `generate_from_chunks()`.

    Args:
        document_id: UUID string of the document
        question: question text (single-part for Phase 3; multi-part routing is Phase 4)
        skip_faithfulness: pass True to skip the judge (faster/cheaper for smoke tests)
        top_k_dense/top_k_sparse/top_n: optional retrieval overrides (defaults from config)

    Returns:
        Cell with parts[0] containing answer, confidence, citations, faithfulness_score.
        Status is DONE or BLOCKED (BLOCKED when guardrail or faithfulness downgrade / fallback).

    Note on APP_ENV=deployed vs local:
        Deployed uses RRFPassthroughReranker (no cross-encoder). Local would raise
        NotImplementedError from the reranker — that path is intentionally not wired
        per AGENTS.md and the Phase 3 prompt; callers should handle that.
    """
    from app.observability.tracer import trace_span

    with trace_span("generation.generate", {"query_preview": question[:60], "skip_faithfulness": skip_faithfulness}) as span_meta:
        # Validate UUID early (mirrors retrieve()'s check for clearer error surface)
        doc_id_str = str(document_id)
        try:
            doc_uuid = UUID(doc_id_str)
        except ValueError as e:
            span_meta["error"] = str(e)
            raise ValueError(f"Invalid document_id UUID: {doc_id_str}") from e

        q_uuid = uuid4()  # question_id for this generation turn

        # Retrieval (dense + BM25 + RRF + reranker)
        kwargs = {}
        if top_k_dense is not None:
            kwargs["top_k_dense"] = top_k_dense
        if top_k_sparse is not None:
            kwargs["top_k_sparse"] = top_k_sparse
        if top_n is not None:
            kwargs["top_n"] = top_n

        retrieval: RetrievalResult = retrieve(doc_id_str, question, **kwargs)

        # Generation from the retrieved chunks
        cell = generate_from_chunks(
            question=question,
            chunks=retrieval.chunks,
            top_score=retrieval.top_score,
            document_id=doc_uuid,
            question_id=q_uuid,
            skip_faithfulness=skip_faithfulness,
        )
        span_meta["status"] = cell.status.value
        span_meta["top_score"] = retrieval.top_score
        span_meta["parts"] = len(cell.parts)
        return cell


def generate_direct(
    retrieval_result: RetrievalResult,
    question: str,
    document_id: str | UUID | None = None,
    skip_faithfulness: bool = False,
) -> Cell:
    """Convenience: generate from an already-obtained RetrievalResult.

    Useful for tests that want to assert on retrieval and generation separately
    without re-running retrieval.
    """
    doc_uuid = UUID(str(document_id)) if document_id else (retrieval_result.chunks[0].document_id if retrieval_result.chunks else uuid4())
    return generate_from_chunks(
        question=question,
        chunks=retrieval_result.chunks,
        top_score=retrieval_result.top_score,
        document_id=doc_uuid,
        question_id=uuid4(),
        skip_faithfulness=skip_faithfulness,
    )
