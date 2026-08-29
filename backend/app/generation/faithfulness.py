from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import FAITHFULNESS_LOG_PATH, FAITHFULNESS_THRESHOLD, NOT_ENOUGH_INFO
from app.models import Chunk

logger = logging.getLogger(__name__)


@dataclass
class FaithfulnessResult:
    """Output of a faithfulness check against the generation context.

    faithfulness_score: 0.0-1.0 where 1.0 = fully entailed by chunks.
    passed: True if score >= threshold and judge says claims are entailed.
    reason: short justification from the judge (for logging/eval).
    raw_judge_output: raw text from the judge LLM (debug).
    """

    faithfulness_score: float
    passed: bool
    reason: str
    raw_judge_output: str = ""


# ── Judge prompt ─────────────────────────────────────────────────────────────
# LLM-as-judge (Groq) — same model as generation, per approved limitation.
# Limitation flag: judge and generator sharing the same model can correlate
# errors; this is accepted for Phase 3 free-tier and documented per
# Implementation Plan §3 / PRD §11.5 deployed-mode gap. Tracked for Phase 7
# eval review.

JUDGE_SYSTEM = """You are a faithfulness judge. Given CONTEXT (top-5 chunks) and an ANSWER, verify whether EVERY claim in the ANSWER is entailed by CONTEXT.

Rules:
- Check each sentence/claim separately.
- A claim is faithful ONLY if its information (facts, numbers, figures, attribution phrases like "standalone"/"consolidated") appears explicitly in CONTEXT or is a direct logical consequence of it.
- Numbers must appear verbatim in CONTEXT to be faithful — rounded or re-formatted numbers that do not match the source exactly are UNFAITHFUL.
- Citation markers ([1], [2], etc.) must point to chunks that actually contain the claimed information.
- If ANSWER is exactly "not enough information" → score 1.0 and passed true (correct fallback, not hallucination).
- Be strict. If any claim is not supported, the whole answer fails.

Respond ONLY with JSON, no other text:
{"faithfulness_score": <float 0.0-1.0>, "passed": <true|false>, "reason": "<short justification>"}"""

JUDGE_USER_TEMPLATE = """CONTEXT:
{context_block}

ANSWER TO JUDGE:
{answer}

Remember: respond ONLY with JSON {{"faithfulness_score": ..., "passed": ..., "reason": "..."}}.
"""


def _format_context_for_judge(chunks: list[Chunk]) -> str:
    parts = []
    for i, c in enumerate(chunks[:5], start=1):
        parts.append(f"[{i}] (page {c.page_number}, section={c.section_type.value}, basis={c.standalone_consolidated.value})\n{c.text}")
    return "\n\n".join(parts) if parts else "(no context — empty chunk list)"


def _parse_judge_json(raw: str) -> tuple[float, bool, str]:
    """Parse judge JSON output into (score, passed, reason). Defensive."""
    # Try direct JSON parse first
    try:
        data = json.loads(raw.strip())
    except json.JSONDecodeError:
        # Try to extract JSON object if model added surrounding text
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                data = json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                raise ValueError(f"Judge output not valid JSON: {raw[:500]!r}")
        else:
            raise ValueError(f"Judge output not valid JSON: {raw[:500]!r}")

    score = float(data.get("faithfulness_score", 0.0))
    # Clamp to 0-1
    score = max(0.0, min(1.0, score))
    passed_raw = data.get("passed", False)
    # Handle string "true"/"false" vs bool
    if isinstance(passed_raw, str):
        passed = passed_raw.lower() in ("true", "1", "yes")
    else:
        passed = bool(passed_raw)
    reason = str(data.get("reason", ""))[:500]
    return score, passed, reason


def check_faithfulness(
    answer: str,
    chunks: list[Chunk],
    threshold: float = FAITHFULNESS_THRESHOLD,
) -> FaithfulnessResult:
    """Run faithfulness check of `answer` against the same `chunks` used for generation.

    This is an NLI-style LLM-as-judge check (Groq). Callable independently and
    as part of the generation flow. Does NOT do a fresh retrieval.

    Args:
        answer: generated answer text (may be NOT_ENOUGH_INFO)
        chunks: the same top-5 chunks used for generation
        threshold: score threshold below which `passed` is forced False even if
            the judge returned passed=True (so caller can tune without prompt change)

    Returns:
        FaithfulnessResult with score, passed, reason.

    Notes:
        - If answer is the fixed fallback string, returns passed=True score=1.0
          without calling the LLM (no hallucination possible).
        - On judge parse failure or LLM error, returns passed=False score=0.0
          and logs the failure. Caller should treat as faithfulness fail.
    """
    from app.observability.tracer import trace_span

    with trace_span(
        "generation.faithfulness",
        {"threshold": threshold, "answer_chars": len(answer) if answer else 0, "chunk_count": len(chunks)},
    ) as span_meta:
        # Fixed fallback is always faithful (no claims to hallucinate)
        if answer.strip().lower() == NOT_ENOUGH_INFO.lower():
            span_meta["faithfulness_score"] = 1.0
            span_meta["passed"] = True
            span_meta["reason"] = "fallback"
            return FaithfulnessResult(
                faithfulness_score=1.0,
                passed=True,
                reason="Answer is the fixed 'not enough information' fallback — no claims to verify.",
                raw_judge_output="",
            )

        if not chunks:
            # No context to verify against — cannot be faithful unless fallback
            logger.warning("check_faithfulness: no chunks provided, answer=%r", answer[:200])
            span_meta["faithfulness_score"] = 0.0
            span_meta["passed"] = False
            span_meta["reason"] = "no_chunks"
            return FaithfulnessResult(
                faithfulness_score=0.0,
                passed=False,
                reason="No context chunks provided for verification.",
                raw_judge_output="",
            )

        if not answer.strip():
            span_meta["faithfulness_score"] = 0.0
            span_meta["passed"] = False
            span_meta["reason"] = "empty_answer"
            return FaithfulnessResult(
                faithfulness_score=0.0,
                passed=False,
                reason="Empty answer.",
                raw_judge_output="",
            )

        context_block = _format_context_for_judge(chunks)
        user_prompt = JUDGE_USER_TEMPLATE.format(context_block=context_block, answer=answer)

        try:
            from app.generation.llm import call_groq, _is_retryable as _check_retryable

            raw = call_groq(JUDGE_SYSTEM, user_prompt)
            score, passed, reason = _parse_judge_json(raw)

            # Enforce threshold: even if judge says passed=True but score is below
            # threshold, force fail (so threshold is the single knob for tuning).
            if score < threshold:
                passed = False
                if not reason:
                    reason = f"Score {score:.2f} below threshold {threshold:.2f}"

            result = FaithfulnessResult(
                faithfulness_score=score,
                passed=passed,
                reason=reason,
                raw_judge_output=raw,
            )

            if not passed:
                _log_failure(answer, chunks, result)

            logger.info(
                "faithfulness check score=%.2f passed=%s reason=%r answer_preview=%r",
                score,
                passed,
                reason,
                answer[:120],
            )
            span_meta["faithfulness_score"] = score
            span_meta["passed"] = passed
            span_meta["reason"] = reason[:200]
            return result

        except Exception as e:
            # Phase 4 fix: propagate retryable Groq errors (429/5xx) so the
            # orchestration layer can retry and/or surface status ERROR, rather
            # than silently downgrading to low/blocked faithfulness.
            _is_retryable_flag = False
            try:
                _is_retryable_flag = _check_retryable(e)
                if not _is_retryable_flag and e.__cause__ is not None:
                    try:
                        _is_retryable_flag = _check_retryable(e.__cause__)  # type: ignore[arg-type]
                    except Exception:
                        pass
            except Exception:
                pass
            if _is_retryable_flag:
                logger.error(
                    "faithfulness judge failed with retryable error (429/5xx), propagating: %s", e, exc_info=True
                )
                span_meta["faithfulness_score"] = 0.0
                span_meta["passed"] = False
                span_meta["reason"] = f"retryable: {type(e).__name__}"
                span_meta["error"] = str(e)[:300]
                raise
            logger.error("faithfulness judge failed: %s", e, exc_info=True)
            span_meta["faithfulness_score"] = 0.0
            span_meta["passed"] = False
            span_meta["reason"] = f"judge_error: {type(e).__name__}"
            span_meta["error"] = str(e)[:300]
            result = FaithfulnessResult(
                faithfulness_score=0.0,
                passed=False,
                reason=f"Judge error: {type(e).__name__}: {e}",
                raw_judge_output=str(e)[:500],
            )
            _log_failure(answer, chunks, result)
            return result


def _log_failure(answer: str, chunks: list[Chunk], result: FaithfulnessResult) -> None:
    """Append a JSONL record for Phase 7 eval consumption."""
    try:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "answer": answer[:2000],
            "faithfulness_score": result.faithfulness_score,
            "passed": result.passed,
            "reason": result.reason,
            "chunk_ids": [str(c.chunk_id) for c in chunks[:5]],
            "page_numbers": [c.page_number for c in chunks[:5]],
            "raw_judge_output": result.raw_judge_output[:1000],
        }
        path = Path(FAITHFULNESS_LOG_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        logger.info("Logged faithfulness failure to %s", path)
    except Exception as e:
        logger.warning("Failed to log faithfulness failure: %s", e)
