from __future__ import annotations

import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.observability.tracer import set_request_id


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Assign X-Request-ID per request for trace correlation.

    Uses incoming X-Request-ID header if present, else uuid4.
    Stores in contextvar so downstream trace_span picks it up without threading it explicitly.
    Echoes header in response for client correlation.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id") or request.headers.get("X-Request-ID")
        request_id = incoming.strip() if incoming and incoming.strip() else str(uuid.uuid4())
        token = set_request_id(request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            # reset contextvar to previous value
            try:
                from app.observability.tracer import _request_id_ctx

                _request_id_ctx.reset(token)
            except Exception:
                set_request_id(None)
