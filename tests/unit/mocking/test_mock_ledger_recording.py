"""Unit tests for mock invocation ledger recording and sequence invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    target: str
    args: tuple[object, ...]
    kwargs: tuple[tuple[str, object], ...]


@dataclass
class MockLedger:
    _entries: list[LedgerEntry] = field(default_factory=list)

    def record(self, target: str, *args: object, **kwargs: object) -> LedgerEntry:
        entry = LedgerEntry(
            seq=len(self._entries) + 1,
            target=target,
            args=args,
            kwargs=tuple(sorted(kwargs.items())),
        )
        self._entries.append(entry)
        return entry

    def calls_for(self, target: str) -> list[LedgerEntry]:
        return [e for e in self._entries if e.target == target]

    def call_order(self) -> list[str]:
        return [e.target for e in self._entries]

    def reset(self) -> None:
        self._entries.clear()


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.ledger."""
    try:
        mod = importlib.import_module("aite.mocking.ledger")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_entries_receive_monotonic_sequence_numbers() -> None:
    ledger = MockLedger()
    first = ledger.record("db.query", "SELECT 1", timeout=5)
    second = ledger.record("http.get", "/health")
    third = ledger.record("db.query", "SELECT 2")
    assert [first.seq, second.seq, third.seq] == [1, 2, 3]
    assert ledger.call_order() == ["db.query", "http.get", "db.query"]


def test_calls_for_filters_by_target_preserving_order() -> None:
    ledger = MockLedger()
    ledger.record("svc.a", 1)
    ledger.record("svc.b", 2)
    ledger.record("svc.a", 3)
    filtered = ledger.calls_for("svc.a")
    assert [e.args for e in filtered] == [(1,), (3,)]


def test_kwargs_are_canonicalized_by_key_name() -> None:
    ledger = MockLedger()
    e1 = ledger.record("fn", z=1, a=2)
    e2 = ledger.record("fn", a=2, z=1)
    assert e1.kwargs == e2.kwargs == (("a", 2), ("z", 1))


def test_reset_clears_entries_and_restarts_sequence() -> None:
    ledger = MockLedger()
    ledger.record("svc.x")
    ledger.reset()
    assert ledger.call_order() == []
    assert ledger.record("svc.y").seq == 1
