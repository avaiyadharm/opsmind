"""HTTP middleware: request id, access logging, metrics, size limit, rate limiting, security headers.

Implemented as one pure-ASGI-friendly ``BaseHTTPMiddleware`` chain for clarity.
"""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.logging import request_id_var
from app.core.observability import metrics
from app.core.structures import LRUCache, TokenBucket

log = logging.getLogger("opsmind.http")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
DOCS_CSP = "default-src 'self' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net"


def _route_label(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


class RateLimiter:
    """Token bucket per client key. Redis fixed-window when Redis is configured (shared
    across API replicas), otherwise per-process buckets held in an LRU (bounded memory)."""

    def __init__(self, per_minute: int, redis=None) -> None:
        self.per_minute = per_minute
        self.redis = redis
        self.buckets: LRUCache[str, TokenBucket] = LRUCache(50_000)

    async def allow(self, key: str) -> bool:
        if self.redis is not None:
            try:
                window = int(time.time() // 60)
                k = f"opsmind:rl:{key}:{window}"
                n = await self.redis.incr(k)
                if n == 1:
                    await self.redis.expire(k, 70)
                return n <= self.per_minute
            except Exception:
                pass  # Redis down -> fall back to local limiting rather than failing open
        b = self.buckets.get(key)
        if b is None:
            b = TokenBucket(rate=self.per_minute / 60.0, burst=max(10, self.per_minute // 6))
            self.buckets.put(key, b)
        return b.allow()


class HttpMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_body: int, limiter: RateLimiter, upload_max: int) -> None:
        super().__init__(app)
        self.max_body, self.limiter, self.upload_max = max_body, limiter, upload_max

    async def dispatch(self, request: Request, call_next) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        if not rid.isalnum() or len(rid) > 64:
            rid = uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            limit = self.upload_max if request.url.path.endswith("/knowledge/documents") else self.max_body
            cl = request.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > limit:
                return self._error(413, "payload_too_large", f"request body exceeds {limit} bytes", rid)
            path = request.url.path
            if path.startswith("/api/"):
                client = request.client.host if request.client else "unknown"
                key = request.headers.get("authorization", "")[:48] or client  # per credential, else per IP
                if not await self.limiter.allow(f"{client}:{key}"):
                    metrics.inc("rate_limited")
                    return self._error(429, "rate_limited", "too many requests", rid)
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error")
            response = self._error(500, "internal_error", "internal server error", rid)
        finally:
            request_id_var.reset(token)
        dur = time.perf_counter() - start
        label = _route_label(request)
        metrics.inc("http_requests", method=request.method, route=label, status=str(response.status_code))
        metrics.observe("http_request_seconds", dur, route=label)
        if response.status_code >= 500:
            metrics.inc("http_errors", route=label)
        response.headers["X-Request-ID"] = rid
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path in ("/docs", "/redoc"):
            response.headers["Content-Security-Policy"] = DOCS_CSP
        if request.url.path not in ("/health", "/metrics"):
            log.info("%s %s", request.method, request.url.path, extra={
                "method": request.method, "path": request.url.path, "status": response.status_code,
                "duration_ms": round(dur * 1e3, 2), "client": request.client.host if request.client else None})
        return response

    @staticmethod
    def _error(status: int, code: str, message: str, rid: str) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message, "request_id": rid}}, status_code=status,
                            headers={"X-Request-ID": rid})
