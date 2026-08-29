from __future__ import annotations

import asyncio
import contextvars
import functools
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator
import logging

logger = logging.getLogger(__name__)

# Context-local identifiers — propagate across async tasks but not threads (FastAPI is async + threadpool).
_request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("argus_request_id", default=None)
_cell_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("argus_cell_id", default=None)


def get_request_id() -> str | None:
    return _request_id_ctx.get()


def set_request_id(request_id: str | None) -> contextvars.Token:
    return _request_id_ctx.set(request_id)


def get_cell_id() -> str | None:
    return _cell_id_ctx.get()


def set_cell_id(cell_id: str | None) -> contextvars.Token:
    return _cell_id_ctx.set(cell_id)


@contextmanager
def trace_span(
    stage: str,
    metadata: dict[str, Any] | None = None,
    request_id: str | None = None,
    cell_id: str | None = None,
) -> Generator[dict[str, Any], None, None]:
    """Context manager that records a timing span as JSONL.

    Usage:
        with trace_span("retrieval.dense_search", {"top_k": 20}) as meta:
            results = dense_search(...)
            meta["returned"] = len(results)
            meta["top_score"] = results[0][1] if results else None

    The yielded dict is mutable — caller may enrich metadata inside the block.
    On exit, a record with request_id/cell_id, stage, start/end timestamps,
    duration_ms, and merged metadata is appended via store.append_span.

    Overhead: ~0.2ms sync append (locked). Per-query ~14 spans << 22s mean latency.
    """
    start_wall = datetime.now(timezone.utc).isoformat()
    start_mono = time.perf_counter()
    # metadata dict that caller can mutate
    span_meta: dict[str, Any] = dict(metadata) if metadata else {}
    # yield mutable dict for enrichment
    try:
        yield span_meta
    finally:
        end_wall = datetime.now(timezone.utc).isoformat()
        duration_ms = (time.perf_counter() - start_mono) * 1000.0
        # Resolve identifiers at exit (may have been set inside block via contextvar)
        resolved_request_id = request_id or _request_id_ctx.get() or _cell_id_ctx.get()
        resolved_cell_id = cell_id or _cell_id_ctx.get()
        record: dict[str, Any] = {
            "request_id": resolved_request_id,
            "cell_id": resolved_cell_id,
            "stage": stage,
            "start_ts": start_wall,
            "end_ts": end_wall,
            "duration_ms": round(duration_ms, 2),
            "metadata": span_meta,
        }
        try:
            from app.observability.store import append_span

            append_span(record)
        except Exception as e:
            # Tracing must never crash the pipeline — log and continue
            logger.warning("trace_span append failed stage=%s: %s", stage, e)


def traced(stage: str, metadata: dict[str, Any] | None = None):
    """Decorator wrapping a function in a trace_span.

    Supports both sync and async functions. Does not alter return value or
    exception propagation. Metadata arg is shallow-copied per invocation.
    """

    def decorator(func):
        if asyncio.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args, **kwargs):
                with trace_span(stage, dict(metadata) if metadata else None) as meta:
                    # allow func to optionally enrich meta via return attribute?
                    result = await func(*args, **kwargs)
                    return result

            return async_wrapper
        else:

            @functools.wraps(func)
            def sync_wrapper(*args, **kwargs):
                with trace_span(stage, dict(metadata) if metadata else None) as meta:
                    result = func(*args, **kwargs)
                    return result

            return sync_wrapper

    return decorator
