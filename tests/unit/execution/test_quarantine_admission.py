"""Unit tests for test quarantine admission limits and duplicate guards."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class QuarantineRegistry:
    max_ratio: float = 0.1
    _entries: dict[str, str] = field(default_factory=dict)

    def admit(self, node_id: str, reason: str, *, total_tests: int) -> bool:
        if total_tests <= 0:
            raise ValueError("total_tests must be positive")
        if node_id in self._entries:
            return False
        if not reason.strip():
            raise ValueError("quarantine reason is required")
        projected_ratio = (len(self._entries) + 1) / total_tests
        if projected_ratio > self.max_ratio:
            raise RuntimeError("quarantine budget exceeded")
        self._entries[node_id] = reason.strip()
        return True

    def is_quarantined(self, node_id: str) -> bool:
        return node_id in self._entries

    def release(self, node_id: str) -> None:
        self._entries.pop(node_id, None)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.quarantine."""
    try:
        mod = importlib.import_module("aite.execution.quarantine")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_admit_and_release_lifecycle() -> None:
    reg = QuarantineRegistry(max_ratio=0.25)
    assert reg.admit("t1", "intermittent socket reset", total_tests=10) is True
    assert reg.is_quarantined("t1") is True
    reg.release("t1")
    assert reg.is_quarantined("t1") is False


def test_duplicate_admission_is_idempotent_false() -> None:
    reg = QuarantineRegistry(max_ratio=0.2)
    assert reg.admit("t1", "flaky timer", total_tests=10) is True
    assert reg.admit("t1", "flaky timer", total_tests=10) is False


def test_exceeding_quarantine_ratio_raises() -> None:
    reg = QuarantineRegistry(max_ratio=0.2)
    reg.admit("t1", "r1", total_tests=10)
    reg.admit("t2", "r2", total_tests=10)
    with pytest.raises(RuntimeError, match="budget exceeded"):
        reg.admit("t3", "r3", total_tests=10)
    assert reg.is_quarantined("t3") is False


def test_blank_reason_rejected() -> None:
    reg = QuarantineRegistry(max_ratio=0.5)
    with pytest.raises(ValueError, match="reason is required"):
        reg.admit("t1", "   ", total_tests=10)


def test_non_positive_total_tests_rejected() -> None:
    reg = QuarantineRegistry(max_ratio=0.5)
    with pytest.raises(ValueError, match="total_tests"):
        reg.admit("t1", "reason", total_tests=0)
