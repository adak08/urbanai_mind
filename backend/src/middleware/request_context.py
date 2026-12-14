"""Attach request metadata and account cache controls."""

import logging
from uuid import uuid4


logger = logging.getLogger("urbanmind.requests")


async def request_context(request, call_next):
    request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/account"):
        response.headers["Cache-Control"] = "private, no-store"
    logger.info("request_id=%s method=%s status=%s", request_id, request.method, response.status_code)
    return response
