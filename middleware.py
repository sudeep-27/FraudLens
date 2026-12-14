import time
import uuid
from collections import defaultdict, deque
from contextvars import ContextVar
from typing import Deque, Dict

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    val = _correlation_id_ctx.get()
    if not val:
        val = str(uuid.uuid4())
        _correlation_id_ctx.set(val)
    return val


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = _correlation_id_ctx.set(cid)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            return response
        finally:
            _correlation_id_ctx.reset(token)


class AuthRateLimiter:
    """In-memory sliding-window rate limiter for authentication endpoints."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> bool:
        now = time.monotonic()
        q = self._buckets[key]
        while q and now - q[0] > self.window_seconds:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now)
        return True

    def reset(self) -> None:
        self._buckets.clear()


auth_rate_limiter = AuthRateLimiter(max_requests=40, window_seconds=60)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.endswith(("/auth/login", "/auth/register", "/auth/forgot-password", "/auth/reset-password")):
            client_ip = request.client.host if request.client else "unknown"
            if not auth_rate_limiter.check(f"{client_ip}:{path}"):
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Too many authentication requests. Please try again shortly.",
                        "code": "RATE_LIMITED",
                        "correlation_id": get_correlation_id(),
                    },
                )
        return await call_next(request)
