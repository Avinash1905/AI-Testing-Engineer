"""Unit tests for module-level mutation score aggregation and threshold gates."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class ModuleStats:
    module: str
    killed: int
    survived: int

    @property
    def score(self) -> float:
        total = self.killed + self.survived
        return 0.0 if total == 0 else self.killed / total


def _aggregate_score(modules: list[ModuleStats]) -> float:
    """Weighted micro-average mutation score across modules."""
    killed = sum(m.killed for m in modules)
    survived = sum(m.survived for m in modules)
    total = killed + survived
    return 0.0 if total == 0 else killed / total


def _evaluate_gate(modules: list[ModuleStats], *, min_overall: float = 0.8, min_module: float = 0.6) -> list[str]:
    """Return failing gate messages if overall or per-module thresholds are missed."""
    failures: list[str] = []
    overall = _aggregate_score(modules)
    if overall < min_overall:
        failures.append(f"overall:{overall:.2f}<{min_overall:.2f}")
    for mod in sorted(modules, key=lambda m: m.module):
        if mod.killed + mod.survived == 0:
            continue
        if mod.score < min_module:
            failures.append(f"module:{mod.module}:{mod.score:.2f}<{min_module:.2f}")
    return failures


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.mutation_report")
    except ImportError:
        pytest.skip("aite.assertions.mutation_report not importable in standalone environment")
    assert mod is not None


def test_aggregate_uses_micro_average_not_unweighted_mean() -> None:
    mods = [
        ModuleStats("big", killed=90, survived=10),
        ModuleStats("tiny", killed=0, survived=2),
    ]
    assert _aggregate_score(mods) == pytest.approx(90 / 102)
    assert _aggregate_score(mods) > 0.85


def test_gate_passes_when_overall_and_modules_meet_thresholds() -> None:
    mods = [
        ModuleStats("a", killed=8, survived=2),
        ModuleStats("b", killed=9, survived=1),
    ]
    assert _evaluate_gate(mods, min_overall=0.8, min_module=0.6) == []


def test_gate_flags_low_module_even_when_overall_passes() -> None:
    mods = [
        ModuleStats("core", killed=95, survived=5),
        ModuleStats("edge", killed=2, survived=8),
    ]
    failures = _evaluate_gate(mods, min_overall=0.8, min_module=0.6)
    assert failures == ["module:edge:0.20<0.60"]


def test_gate_skips_modules_with_zero_mutants() -> None:
    mods = [ModuleStats("empty", killed=0, survived=0), ModuleStats("ok", killed=10, survived=0)]
    assert _evaluate_gate(mods) == []
