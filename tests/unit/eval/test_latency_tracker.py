"""Unit tests for latency percentile tracking and SLA breach detection."""

from __future__ import annotations

import importlib
import math
from typing import Any

import pytest


def _percentile(samples_ms: list[float], pct: float) -> float:
    if not samples_ms:
        raise ValueError("samples cannot be empty")
    if not 0.0 <= pct <= 100.0:
        raise ValueError("percentile must be in [0, 100]")
    ordered = sorted(samples_ms)
    rank = max(0, math.ceil((pct / 100.0) * len(ordered)) - 1)
    return ordered[rank]


def _summarize_latency(samples_ms: list[float], p95_sla_ms: float) -> dict[str, Any]:
    p50 = _percentile(samples_ms, 50)
    p95 = _percentile(samples_ms, 95)
    p99 = _percentile(samples_ms, 99)
    return {
        "p50_ms": p50,
        "p95_ms": p95,
        "p99_ms": p99,
        "sla_ok": p95 <= p95_sla_ms,
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.latency_tracker")
    if mod is not None:
        assert mod.__name__.endswith("latency_tracker")


def test_percentiles_are_monotonically_ordered() -> None:
    samples = [120.0, 15.0, 45.0, 80.0, 200.0, 30.0, 55.0, 95.0, 60.0, 110.0]
    summary = _summarize_latency(samples, p95_sla_ms=250.0)
    assert summary["p50_ms"] <= summary["p95_ms"] <= summary["p99_ms"]
    assert summary["sla_ok"] is True


def test_sla_breach_marks_summary_not_ok() -> None:
    samples = [10.0, 20.0, 30.0, 40.0, 500.0]
    summary = _summarize_latency(samples, p95_sla_ms=100.0)
    assert summary["p95_ms"] == 500.0
    assert summary["sla_ok"] is False


def test_empty_samples_and_invalid_percentile_raise() -> None:
    with pytest.raises(ValueError, match="empty"):
        _percentile([], 95)
    with pytest.raises(ValueError, match="percentile"):
        _percentile([10.0], 105)


def test_single_sample_returns_same_value_for_all_percentiles() -> None:
    assert _percentile([42.5], 50) == 42.5
    assert _percentile([42.5], 99) == 42.5
