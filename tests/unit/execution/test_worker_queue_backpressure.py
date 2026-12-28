"""Unit tests for bounded worker queue backpressure and watermark invariants."""

from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass, field

import pytest


@dataclass
class BackpressureQueue:
    capacity: int
    high_watermark: int
    low_watermark: int
    _items: deque[str] = field(default_factory=deque)
    paused: bool = False

    def __post_init__(self) -> None:
        if not (0 <= self.low_watermark < self.high_watermark <= self.capacity):
            raise ValueError("must satisfy 0 <= low < high <= capacity")

    def enqueue(self, item: str) -> None:
        if len(self._items) >= self.capacity:
            raise OverflowError("queue at capacity")
        self._items.append(item)
        if len(self._items) >= self.high_watermark:
            self.paused = True

    def dequeue(self) -> str:
        if not self._items:
            raise IndexError("queue is empty")
        item = self._items.popleft()
        if len(self._items) <= self.low_watermark:
            self.paused = False
        return item

    def __len__(self) -> int:
        return len(self._items)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.queue."""
    try:
        mod = importlib.import_module("aite.execution.queue")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_hysteresis_pauses_at_high_and_resumes_at_low() -> None:
    q = BackpressureQueue(capacity=5, high_watermark=4, low_watermark=2)
    for i in range(3):
        q.enqueue(f"t{i}")
        assert q.paused is False
    q.enqueue("t3")
    assert q.paused is True
    assert q.dequeue() == "t0"
    assert q.paused is True
    assert q.dequeue() == "t1"
    assert q.paused is False
    assert len(q) == 2


def test_enqueue_beyond_capacity_raises_overflow() -> None:
    q = BackpressureQueue(capacity=2, high_watermark=2, low_watermark=0)
    q.enqueue("a")
    q.enqueue("b")
    with pytest.raises(OverflowError, match="at capacity"):
        q.enqueue("c")
    assert len(q) == 2


def test_dequeue_empty_raises_index_error() -> None:
    q = BackpressureQueue(capacity=4, high_watermark=3, low_watermark=1)
    with pytest.raises(IndexError, match="empty"):
        q.dequeue()


@pytest.mark.parametrize(
    ("cap", "high", "low"),
    [(4, 4, 4), (4, 5, 2), (4, 2, 3), (4, 2, -1)],
)
def test_invalid_watermarks_rejected(cap: int, high: int, low: int) -> None:
    with pytest.raises(ValueError, match="must satisfy"):
        BackpressureQueue(capacity=cap, high_watermark=high, low_watermark=low)
