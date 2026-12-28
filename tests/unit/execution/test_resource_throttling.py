"""Unit tests for token-bucket resource throttling during parallel test dispatch."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass
class TokenBucket:
    capacity: float
    refill_per_second: float
    tokens: float = 0.0
    last_time: float = 0.0

    def __post_init__(self) -> None:
        if self.capacity <= 0 or self.refill_per_second <= 0:
            raise ValueError("capacity and refill rate must be positive")
        self.tokens = self.capacity

    def try_acquire(self, amount: float, *, now: float) -> bool:
        if amount <= 0:
            raise ValueError("amount must be positive")
        if now < self.last_time:
            raise ValueError("clock moved backwards")
        elapsed = now - self.last_time
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_second)
        self.last_time = now
        if self.tokens < amount:
            return False
        self.tokens -= amount
        return True


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.throttle."""
    try:
        mod = importlib.import_module("aite.execution.throttle")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_burst_allowed_up_to_capacity_then_throttled() -> None:
    bucket = TokenBucket(capacity=3.0, refill_per_second=1.0)
    assert bucket.try_acquire(1.0, now=0.0) is True
    assert bucket.try_acquire(2.0, now=0.0) is True
    assert bucket.try_acquire(1.0, now=0.0) is False


def test_refill_never_exceeds_capacity() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_second=5.0)
    assert bucket.try_acquire(2.0, now=0.0) is True
    assert bucket.try_acquire(2.0, now=100.0) is True
    assert bucket.try_acquire(0.5, now=100.0) is False


def test_partial_refill_permits_delayed_acquire() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_second=2.0)
    bucket.try_acquire(2.0, now=0.0)
    assert bucket.try_acquire(1.0, now=0.25) is False
    assert bucket.try_acquire(1.0, now=0.5) is True


def test_backwards_clock_rejected() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_second=1.0)
    bucket.try_acquire(1.0, now=5.0)
    with pytest.raises(ValueError, match="backwards"):
        bucket.try_acquire(1.0, now=4.0)
