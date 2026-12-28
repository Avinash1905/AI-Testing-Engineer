"""Middleware utilities for the `aite` HTTP API.

Provides framework-agnostic security headers, request correlation IDs,
structured timing logs, and an in-memory sliding-window rate limiter,
plus optional FastAPI/Starlette integration when installed.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, Mapping, Optional

logger = logging.getLogger("aite.api.middleware")

DEFAULT_SECURITY_HEADERS: Dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-store",
}

REQUEST_ID_HEADER = "X-Request-ID"


@dataclass
class RequestContext:
    """Lightweight per-request metadata container."""

    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    method: str = "GET"
    path: str = "/"
    client_ip: str = "127.0.0.1"
    started_at: float = field(default_factory=time.perf_counter)

    def elapsed_ms(self) -> float:
        """Return elapsed wall time in milliseconds."""
        return round((time.perf_counter() - self.started_at) * 1000.0, 3)


def build_security_headers(
    extra: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """Return baseline security headers merged with optional overrides."""
    headers = dict(DEFAULT_SECURITY_HEADERS)
    if extra:
        headers.update(extra)
    return headers


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by client identifier."""

    def __init__(self, max_requests: int = 120, window_seconds: float = 60.0) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        """Check whether a request from `key` is permitted and record it."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(ts)
            return True

    def remaining(self, key: str, now: Optional[float] = None) -> int:
        """Return remaining request budget for `key` in the current window."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if not bucket:
                return self.max_requests
            active = sum(1 for item in bucket if item > cutoff)
            return max(0, self.max_requests - active)

    def reset(self, key: Optional[str] = None) -> None:
        """Clear rate-limit history for a single key or all keys."""
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)


def register_middlewares(
    app: Any,
    *,
    cors_origins: Optional[list[str]] = None,
    rate_limit_per_minute: int = 120,
    extra_security_headers: Optional[Mapping[str, str]] = None,
) -> InMemoryRateLimiter:
    """Attach CORS, request ID, timing, security headers, and rate limiting.

    Safely skips Starlette/FastAPI middleware registration when `app` is the
    stdlib fallback application.
    """
    limiter = InMemoryRateLimiter(max_requests=rate_limit_per_minute, window_seconds=60.0)
    sec_headers = build_security_headers(extra_security_headers)

    if not hasattr(app, "middleware"):
        return limiter

    try:
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import JSONResponse
    except ImportError:
        return limiter

    origins = cors_origins or ["http://localhost:5173", "http://127.0.0.1:5173"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def aite_request_middleware(request: Any, call_next: Callable[[Any], Any]) -> Any:
        req_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        client_host = request.client.host if getattr(request, "client", None) else "unknown"
        ctx = RequestContext(
            request_id=req_id,
            method=request.method,
            path=request.url.path,
            client_ip=client_host,
        )

        if not limiter.allow(client_host):
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded", "request_id": ctx.request_id},
                headers={**sec_headers, REQUEST_ID_HEADER: ctx.request_id},
            )

        response = await call_next(request)
        for header, value in sec_headers.items():
            response.headers.setdefault(header, value)
        response.headers[REQUEST_ID_HEADER] = ctx.request_id
        response.headers["X-Process-Time-Ms"] = str(ctx.elapsed_ms())

        logger.info(
            "api_request method=%s path=%s status=%s elapsed_ms=%s request_id=%s",
            ctx.method,
            ctx.path,
            getattr(response, "status_code", 0),
            ctx.elapsed_ms(),
            ctx.request_id,
        )
        return response

    return limiter
