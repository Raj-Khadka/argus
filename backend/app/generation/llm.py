from __future__ import annotations

import logging
import re
import time

from app.config import get_settings

logger = logging.getLogger(__name__)

# Qwen reasoning models return <think> tags by default (reasoning_format=raw).
# We force hidden to keep content clean for our citation/fallback JSON parsing.
# Pattern to strip any leaked <think> blocks defensively.
_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks if present (defensive for Qwen raw format)."""
    return _THINK_TAG_RE.sub("", text).strip()


def _create_chat_completion(client, model: str, messages, temperature: float, max_tokens: int):
    """Create chat completion with Qwen-aware reasoning handling.

    Qwen 3.x reasoning models (qwen/qwen3.6-27b, qwen/qwen3.8-27b) default to
    reasoning with <think> tags (reasoning_format=raw) and consume many
    completion tokens for reasoning. With max_tokens=1024, reasoning alone can
    exhaust the budget (seen live: hidden with 1024 reasoning_tokens and empty
    content). For Argus's extraction tasks (financial figure lookup, JSON judge)
    reasoning is not needed — we disable it via reasoning_effort=none for Qwen,
    which yields concise answers within 1024 tokens and avoids <think> pollution
    that broke citation parsing and faithfulness JSON.

    For other models (gpt-oss etc.) reasoning is already in a separate field
    and does not pollute content, so we don't set reasoning_effort.

    Falls back gracefully if the SDK doesn't support reasoning_effort/format.
    """
    kwargs: dict = {}
    if model.startswith("qwen/"):
        # Disable reasoning for extraction — keeps completion_tokens low (39 vs 1024)
        # and avoids <think> tags breaking parsers. Verified live 2026-08-30:
        #   effort none -> 39 tokens, finish stop, content clean
        #   effort default raw -> 3216 chars with <think> + length truncation
        #   hidden + 1024 reasoning_tokens -> empty content due to budget exhaustion
        kwargs["reasoning_effort"] = "none"
        # Also set hidden to double-ensure no think tags even if effort handling changes
        kwargs["reasoning_format"] = "hidden"
    try:
        return client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
    except TypeError as e:
        # Older groq SDK without reasoning_* support
        if "reasoning_effort" in str(e) or "reasoning_format" in str(e):
            logger.warning("reasoning_* not supported for %s (%s) — retrying without", model, e)
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        raise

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
    fallback_model: str | None = getattr(settings, "groq_fallback_model", None)
    # Normalize empty string to None (disable fallback)
    if isinstance(fallback_model, str) and not fallback_model.strip():
        fallback_model = None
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
            "fallback_model": fallback_model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "prompt_chars": len(system_prompt) + len(user_prompt),
            "ttft_ms": None,
            "ttft_note": _TTFT_NOTE,
            "attempts": max_retries,
            "fallback_attempted": False,
            "model_used": None,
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
                resp = _create_chat_completion(
                    client,
                    model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                latency = time.monotonic() - start
                text = _strip_think_tags((resp.choices[0].message.content or "").strip())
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
                span_meta["model_used"] = model
                span_meta["fallback_attempted"] = False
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

        # ── Fallback tier: request-level fallback after primary exhausts ──────
        # Primary gets full max_retries budget first; fallback is a single
        # fresh attempt with its own small retry budget (2 attempts: try + one retry
        # on retryable) before raising RuntimeError. Orchestration layer contract
        # (status: "error" on Groq exhaustion) is preserved — both tiers exhausted
        # raises same RuntimeError as today.
        if fallback_model and fallback_model.strip() and fallback_model != model:
            logger.warning(
                "Primary model %s exhausted after %d attempts (%s) — falling back to %s",
                model,
                max_retries,
                last_exc,
                fallback_model,
            )
            span_meta["fallback_attempted"] = True
            span_meta["fallback_model"] = fallback_model
            fallback_max_retries = 2  # try + one retry on retryable
            fallback_backoff = initial_backoff_s
            fallback_last_exc: Exception | None = None
            for fb_attempt in range(1, fallback_max_retries + 1):
                try:
                    logger.info(
                        "call_groq fallback attempt=%d/%d model=%s (primary=%s) prompt_chars=%d",
                        fb_attempt,
                        fallback_max_retries,
                        fallback_model,
                        model,
                        len(system_prompt) + len(user_prompt),
                    )
                    span_meta["fallback_attempt"] = fb_attempt
                    start = time.monotonic()
                    resp = _create_chat_completion(
                        client,
                        fallback_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    latency = time.monotonic() - start
                    text = _strip_think_tags((resp.choices[0].message.content or "").strip())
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
                            "call_groq fallback done model=%s latency=%.2fs prompt_tokens=%s completion_tokens=%s total=%s",
                            fallback_model,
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
                        logger.info("call_groq fallback done model=%s latency=%.2fs chars=%d", fallback_model, latency, len(text))
                    logger.debug("call_groq fallback response preview: %r", text[:400])
                    span_meta["status"] = "ok"
                    span_meta["chars"] = len(text)
                    span_meta["model_used"] = fallback_model
                    # Keep original "model" field as primary for audit; model_used shows actual
                    return text
                except Exception as fe:
                    fallback_last_exc = fe
                    span_meta["fallback_last_error"] = f"{type(fe).__name__}: {fe}"[:500]
                    if _is_retryable(fe) and fb_attempt < fallback_max_retries:
                        logger.warning(
                            "call_groq fallback retry %d/%d after error (%s): %s — backing off %.1fs",
                            fb_attempt,
                            fallback_max_retries,
                            type(fe).__name__,
                            fe,
                            fallback_backoff,
                        )
                        time.sleep(fallback_backoff)
                        fallback_backoff *= 2
                        continue
                    logger.error("call_groq fallback failed on attempt %d: %s", fb_attempt, fe, exc_info=True)
                    span_meta["status"] = "error"
                    break
            # Fallback exhausted — preserve fallback error as cause for final raise
            if fallback_last_exc is not None:
                last_exc = fallback_last_exc
            span_meta["model_used"] = fallback_model  # record that fallback was tried
        else:
            if fallback_model == model:
                logger.info("Fallback model same as primary (%s) — skipping fallback tier", model)
            span_meta["model_used"] = model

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
