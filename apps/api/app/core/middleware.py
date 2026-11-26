import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Attaches a correlation ID to every response (X-Correlation-Id,
    generated if not supplied) and a coarse server processing time
    (X-Response-Time, e.g. "12.3ms"). The timing is a lightweight,
    non-secret signal for the Management performance work - it covers this
    middleware inward (route handler + DB), not network transfer.
    """

    async def dispatch(self, request: Request, call_next):
        correlation_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = correlation_id
        response.headers["X-Response-Time"] = f"{(time.perf_counter() - start) * 1000.0:.1f}ms"
        return response
