"""Core module contract and smoke tests."""

from __future__ import annotations

from aite.api.middleware import InMemoryRateLimiter, RequestContext, build_security_headers
from aite.api.schemas import ScanRequest, dump_model, load_model


def test_security_headers_baseline() -> None:
    headers = build_security_headers({"X-Custom": "1"})
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["X-Custom"] == "1"


def test_request_context_elapsed_ms() -> None:
    ctx = RequestContext(method="POST", path="/api/v1/scan")
    assert ctx.request_id
    assert ctx.elapsed_ms() >= 0.0


def test_rate_limiter_sliding_window() -> None:
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.allow("client-a", now=100.0) is True
    assert limiter.allow("client-a", now=101.0) is True
    assert limiter.allow("client-a", now=102.0) is False
    assert limiter.remaining("client-a", now=102.0) == 0
    assert limiter.allow("client-a", now=111.0) is True


def test_schema_round_trip() -> None:
    req = ScanRequest(repo_path=".")
    raw = dump_model(req)
    restored = load_model(ScanRequest, raw)
    assert restored.repo_path == "."
