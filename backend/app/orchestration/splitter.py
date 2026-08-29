from __future__ import annotations

import json
import logging
import re

logger = logging.getLogger(__name__)

# ── Config ─────────────────────────────────────────────────────────────────
# Max sub-questions produced; cap to avoid Groq burst on free tier.
SPLIT_MAX_PARTS: int = 3
# Groq call retries for splitting (lighter than generation's 3; sequential parts already amplify calls)
SPLIT_MAX_RETRIES: int = 2
SPLIT_INITIAL_BACKOFF_S: float = 1.0

# ── Prompt ─────────────────────────────────────────────────────────────────
# LLM-based splitting is preferred for robustness (per FR-25). The model must
# return a JSON list of independent questions. Deterministic fallback is below.
SPLIT_SYSTEM = """You split multi-part financial questions into independent sub-questions.

Rules:
- Return ONLY a JSON array of strings, e.g. ["What is X?", "What are Y?"]
- Each entry must be a self-contained question (include entity/timeframe context).
- Preserve standalone vs consolidated / period context in each sub-question.
- Produce 2-3 entries if the input truly has multiple independent information needs; otherwise return a single-element array with the original question rephrased minimally.
- Do NOT invent entities or time periods not in the input.
- No preamble, no markdown, no extra keys — JSON array only."""

SPLIT_USER_TEMPLATE = """Question to split:
{question}

Remember: respond ONLY with JSON array, e.g. ["Question 1?", "Question 2?"]. If the input is a single question, return ["<original question>"]."""


def split_question(question: str) -> list[str]:
    """Split a possibly multi-part question into sub-questions.

    Uses a Groq LLM call to decompose. On any failure (Groq 429/timeout,
    malformed JSON, empty result) falls back to a single-part list containing
    the original question — never raises, never crashes the caller.

    Failure mode (documented per Phase 4 req 2): network/rate-limit, invalid
    JSON, wrong shape, or >SPLIT_MAX_PARTS entries all trigger the fallback.
    This guarantees a single-part question still produces exactly one CellPart
    and a multi-part failure degrades to single retrieval→generation, not an
    API 500.

    Args:
        question: non-empty trimmed question string (caller validates emptiness)

    Returns:
        List of 1..SPLIT_MAX_PARTS question strings, in order to resolve.
        Always at least one element.

    Note:
        This function is synchronous and called sequentially per orchestration
        request (Phase 4 build decision: sequential parts execution to avoid
        Groq free-tier burst). Latency ≈ one extra Groq call when splitting
        succeeds.
    """
    from app.observability.tracer import trace_span

    with trace_span("orchestration.split_question", {"query_preview": question[:80]}) as span_meta:
        original = question.strip()
        if not original:
            span_meta["sub_questions"] = 1
            span_meta["mode"] = "empty"
            return [original]

        # Short-circuit heuristic: if no candidate split signal, avoid LLM call.
        # This saves a Groq call for the common single-part case and reduces
        # 429 pressure. The LLM is still the authority — we only skip it when
        # the question is clearly single-part.
        # Signal: contains ' and ' / ';' / ' also ' / ' as well as ' / '?' count >1
        # But even with signal we still call LLM; without signal we can still
        # return single-part without call. This is an optimisation, not a rule.
        if not _looks_multi_part(original):
            logger.info("split_question: heuristic single-part — skipping LLM split question=%r", original[:80])
            span_meta["sub_questions"] = 1
            span_meta["mode"] = "heuristic_single"
            return [original]

        try:
            sub_questions = _llm_split(original)
            validated = _validate_and_normalize(sub_questions, original)
            if validated is None:
                logger.warning(
                    "split_question: validation failed for LLM output %r — fallback to single-part question=%r",
                    sub_questions,
                    original[:80],
                )
                span_meta["sub_questions"] = 1
                span_meta["mode"] = "validation_fallback"
                return [original]
            logger.info(
                "split_question: LLM split %r -> %d parts %r",
                original[:80],
                len(validated),
                [q[:60] for q in validated],
            )
            span_meta["sub_questions"] = len(validated)
            span_meta["mode"] = "llm_split"
            span_meta["parts_preview"] = [q[:60] for q in validated]
            return validated
        except Exception as e:
            logger.warning(
                "split_question: LLM split failed (%s: %s) — fallback to single-part question=%r",
                type(e).__name__,
                e,
                original[:80],
            )
            span_meta["sub_questions"] = 1
            span_meta["mode"] = "error_fallback"
            span_meta["error"] = f"{type(e).__name__}: {e}"[:300]
            return [original]


def _looks_multi_part(question: str) -> bool:
    """Cheap heuristic: does the question likely contain multiple info needs?"""
    q = question.lower()
    # Explicit conjunctions / punctuation that often signal multi-part
    if " and " in q or ";" in q or " also " in q or " as well as " in q:
        return True
    # Multiple question marks
    if q.count("?") > 1:
        return True
    # "what is ... and what are ..." pattern (covers PRD example)
    if re.search(r"\bwhat\b.*\band\b.*\bwhat\b", q):
        return True
    # "how much ... and ..." / "when ... and ..."
    if re.search(r"\b(how|when|where|why|which)\b.*\band\b", q):
        return True
    return False


def _llm_split(question: str) -> list[str]:
    """Call Groq to split. Raises on failure (caller handles fallback)."""
    from app.generation.llm import call_groq

    system = SPLIT_SYSTEM
    user = SPLIT_USER_TEMPLATE.format(question=question)
    # Reuse call_groq's retry/backoff (SPLIT_MAX_RETRIES lighter than generation's 3)
    raw = call_groq(
        system_prompt=system,
        user_prompt=user,
        max_retries=SPLIT_MAX_RETRIES,
        initial_backoff_s=SPLIT_INITIAL_BACKOFF_S,
    )
    return _parse_split_output(raw)


def _parse_split_output(raw: str) -> list[str]:
    """Parse raw LLM output into list[str]. Raises ValueError if not parseable."""
    text = raw.strip()
    if not text:
        raise ValueError("empty LLM split output")

    # Try direct JSON parse first
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return data
        # Some models wrap in {"questions": [...]}
        if isinstance(data, dict):
            for key in ("questions", "sub_questions", "parts", "result"):
                if key in data and isinstance(data[key], list):
                    return data[key]
        raise ValueError(f"expected JSON array, got {type(data).__name__}: {text[:300]!r}")
    except json.JSONDecodeError:
        pass

    # Try to extract JSON array substring if model added prose
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            data = json.loads(candidate)
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

    # Last resort: parse numbered/bulleted list (e.g. "1. ...\n2. ...")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # Filter lines that look like questions
    parsed: list[str] = []
    for line in lines:
        # Strip leading "1.", "1)", "-", "*", etc.
        cleaned = re.sub(r"^[\d]+[\.\)]\s*", "", line)
        cleaned = re.sub(r"^[-*•]\s*", "", cleaned)
        cleaned = cleaned.strip().strip('"').strip("'").strip()
        if cleaned and ("?" in cleaned or len(cleaned.split()) >= 4):
            # Ensure ends with ?
            if not cleaned.endswith("?"):
                cleaned = cleaned.rstrip(".") + "?"
            parsed.append(cleaned)
    if parsed:
        return parsed

    raise ValueError(f"Unparseable split output: {text[:500]!r}")


def _validate_and_normalize(candidates: list, original: str) -> list[str] | None:
    """Validate LLM output shape and normalize. Returns None if invalid (trigger fallback)."""
    if not isinstance(candidates, list):
        return None
    if not candidates:
        return None
    # Cap to max parts (take first N and warn)
    if len(candidates) > SPLIT_MAX_PARTS:
        logger.warning(
            "split_question: LLM returned %d parts, truncating to %d",
            len(candidates),
            SPLIT_MAX_PARTS,
        )
        candidates = candidates[:SPLIT_MAX_PARTS]

    normalized: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        if not isinstance(item, str):
            return None
        q = item.strip()
        if not q:
            continue
        # Guard against absurdly long hallucinated sub-questions
        if len(q) > 500:
            q = q[:500].strip()
        # Deduplicate case-insensitive
        key = q.lower()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(q)

    if not normalized:
        return None
    # If effectively single-part (one item that equals original when normalized), keep single
    if len(normalized) == 1 and normalized[0].strip().lower().rstrip("?") == original.strip().lower().rstrip("?"):
        return normalized
    return normalized
