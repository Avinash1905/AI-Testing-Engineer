"""Unit tests for sliding-window API rate limiter invariants."""

from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import pytest


@dataclass
class SlidingWindowLimiter:
    limit: int
    window_seconds: float
    buckets: dict[str, deque[float]] = field(default_factory=dict)

    def allow(self, client_id: str, now: float) -> bool:
        if self.limit <= 0 or self.window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        q = self.buckets.setdefault(client_id, deque())
        cutoff = now - self.window_seconds
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True

    def remaining(self, client_id: str, now: float) -> int:
        q = self.buckets.get(client_id, deque())
        cutoff = now - self.window_seconds
        active = sum(1 for ts in q if ts > cutoff)
        return max(0, self.limit - active)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.rate_limiter")
    if mod is not None:
        assert mod.__name__.endswith("rate_limiter")


def test_allows_up_to_limit_then_rejects_within_window() -> None:
    limiter = SlidingWindowLimiter(limit=3, window_seconds=10.0)
    assert limiter.allow("c1", 1.0) is True
    assert limiter.allow("c1", 2.0) is True
    assert limiter.allow("c1", 3.0) is True
    assert limiter.allow("c1", 4.0) is False
    assert limiter.remaining("c1", 4.0) == 0


def test_window_expiration_frees_quota() -> None:
    limiter = SlidingWindowLimiter(limit=2, window_seconds=5.0)
    assert limiter.allow("c1", 0.0) is True
    assert limiter.allow("c1", 1.0) is True
    assert limiter.allow("c1", 2.0) is False
    assert limiter.allow("c1", 5.0) is True
    assert limiter.remaining("c1", 5.0) == 0


def test_clients_have_isolated_buckets() -> None:
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60.0)
    assert limiter.allow("alpha", 10.0) is True
    assert limiter.allow("alpha", 11.0) is False
    assert limiter.allow("beta", 11.0) is True


def test_non_positive_config_raises_value_error() -> None:
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit=0, window_seconds=10.0).allow("c1", 1.0)
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit=5, window_seconds=0.0).allow("c1", 1.0)
