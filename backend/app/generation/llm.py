from __future__ import annotations

import logging
import time

from app.config import get_settings

logger = logging.getLogger(__name__)

# Phase 8 tracing (lightweight, non-invasive — does not change return semantics)
_TTFT_NOTE = (
    "non-streaming Groq client — total latency reported, TTFT not separable "
    "without streaming (see backend/app/observability/README.md)"
)

# Groq client is created per-call (lightweight). No global hardcoded model string —
# model comes from app.config via get_settings().groq_model (see config.py:73).


def get_groq_client():
    """Return a Groq client using the configured API key.

    Raises:
        RuntimeError: if GROQ_API_KEY is missing (should have been caught at startup).
    """
    from groq import Groq

    settings = get_settings()
    api_key = settings.groq_api_key.get_secret_value() if settings.groq_api_key else None
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is required for generation but is not set")
    return Groq(api_key=api_key)


def call_groq(
    system_prompt: str,
    user_prompt: str,
    max_retries: int = 3,
    initial_backoff_s: float = 1.0,
) -> str:
    """Call Groq chat completions with retry on rate-limit / transient errors.

    Uses model, max_tokens, temperature from config (swappable without code change).

    Args:
        system_prompt: strict context-only rules
        user_prompt: CONTEXT + QUESTION block built by prompt.build_prompt
        max_retries: attempts including first try
        initial_backoff_s: base for exponential backoff on 429/5xx

    Returns:
        Generated text (stripped). May be the fixed NOT_ENOUGH_INFO string.

    Raises:
        RuntimeError: if all retries fail.
    """
    settings = get_settings()
    model = settings.groq_model
    max_tokens = settings.groq_max_tokens
    temperature = settings.groq_temperature

    client = get_groq_client()

    backoff = initial_backoff_s
    last_exc: Exception | None = None

    # Phase 8: wrap entire call (including retries/backoff) in a trace span.
    # Metadata includes model, token usage (when available), latency, TTFT note.
    from app.observability.tracer import trace_span

    with trace_span(
        "generation.llm",
        metadata={
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "prompt_chars": len(system_prompt) + len(user_prompt),
            "ttft_ms": None,
            "ttft_note": _TTFT_NOTE,
            "attempts": max_retries,
        },
    ) as span_meta:
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(
                    "call_groq attempt=%d/%d model=%s temp=%s max_tokens=%d prompt_chars=%d",
                    attempt,
                    max_retries,
                    model,
                    temperature,
                    max_tokens,
                    len(system_prompt) + len(user_prompt),
                )
                span_meta["attempt"] = attempt
                start = time.monotonic()
                resp = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                latency = time.monotonic() - start
                text = (resp.choices[0].message.content or "").strip()
                # Token usage if available — capture into trace (Req 2: every generation call)
                usage = getattr(resp, "usage", None)
                if usage:
                    prompt_tokens = getattr(usage, "prompt_tokens", None)
                    completion_tokens = getattr(usage, "completion_tokens", None)
                    total_tokens = getattr(usage, "total_tokens", None)
                    span_meta["prompt_tokens"] = prompt_tokens
                    span_meta["completion_tokens"] = completion_tokens
                    span_meta["total_tokens"] = total_tokens
                    span_meta["latency_ms"] = round(latency * 1000, 2)
                    logger.info(
                        "call_groq done model=%s latency=%.2fs prompt_tokens=%s completion_tokens=%s total=%s",
                        model,
                        latency,
                        prompt_tokens if prompt_tokens is not None else "?",
                        completion_tokens if completion_tokens is not None else "?",
                        total_tokens if total_tokens is not None else "?",
                    )
                else:
                    span_meta["prompt_tokens"] = None
                    span_meta["completion_tokens"] = None
                    span_meta["total_tokens"] = None
                    span_meta["latency_ms"] = round(latency * 1000, 2)
                    logger.info("call_groq done model=%s latency=%.2fs chars=%d", model, latency, len(text))
                logger.debug("call_groq response preview: %r", text[:400])
                span_meta["status"] = "ok"
                span_meta["chars"] = len(text)
                return text

            except Exception as e:
                last_exc = e
                span_meta["last_error"] = f"{type(e).__name__}: {e}"[:500]
                if _is_retryable(e) and attempt < max_retries:
                    logger.warning(
                        "call_groq retry %d/%d after error (%s): %s — backing off %.1fs",
                        attempt,
                        max_retries,
                        type(e).__name__,
                        e,
                        backoff,
                    )
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                logger.error("call_groq failed on attempt %d: %s", attempt, e, exc_info=True)
                span_meta["status"] = "error"
                break

        raise RuntimeError(f"Groq call failed after {max_retries} attempts: {last_exc}") from last_exc


def _is_retryable(exc: Exception) -> bool:
    """True for rate limits / transient 5xx that are worth retrying."""
    name = type(exc).__name__
    if name in {"RateLimitError", "InternalServerError", "APIConnectionError", "APITimeoutError", "ServiceUnavailableError"}:
        return True
    # Groq SDK wraps; check status_code / status attributes
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    # also check nested .response.status_code
    if status is None:
        resp = getattr(exc, "response", None)
        if resp is not None:
            status = getattr(resp, "status_code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    msg = str(exc).lower()
    if "rate limit" in msg or "429" in msg or "too many requests" in msg:
        return True
    return False
