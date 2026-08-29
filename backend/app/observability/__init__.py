"""Observability — lightweight tracing for Phase 8.

Exports canonical helpers so callers do not import internals directly.
"""

from app.observability.tracer import get_request_id, set_request_id, trace_span, traced  # noqa: F401
from app.observability.store import append_query_log, append_span  # noqa: F401
