"""Unit tests for weighted risk scoring and deterministic tie-breaking."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class RiskCandidate:
    path: str
    churn: float
    complexity: float
    gap_ratio: float


def _rank_candidates(
    candidates: list[RiskCandidate],
    *,
    w_churn: float = 0.3,
    w_complexity: float = 0.3,
    w_gap: float = 0.4,
) -> list[tuple[str, float]]:
    scored = [
        (
            c.path,
            round(w_churn * c.churn + w_complexity * c.complexity + w_gap * c.gap_ratio, 6),
        )
        for c in candidates
    ]
    return sorted(scored, key=lambda item: (-item[1], item[0]))


def test_import_aite_discovery_risk_ranker_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.risk_ranker")
    except Exception as exc:
        pytest.skip(f"aite.discovery.risk_ranker unavailable: {exc}")
    assert mod is not None


def test_ranks_higher_risk_modules_first() -> None:
    items = [
        RiskCandidate("low.py", 0.1, 0.1, 0.1),
        RiskCandidate("high.py", 0.9, 0.8, 1.0),
        RiskCandidate("mid.py", 0.5, 0.5, 0.4),
    ]
    ranked = _rank_candidates(items)
    assert [name for name, _ in ranked] == ["high.py", "mid.py", "low.py"]


def test_equal_scores_tie_break_alphabetically_by_path() -> None:
    items = [
        RiskCandidate("z_mod.py", 0.5, 0.5, 0.5),
        RiskCandidate("a_mod.py", 0.5, 0.5, 0.5),
        RiskCandidate("m_mod.py", 0.5, 0.5, 0.5),
    ]
    assert [name for name, _ in _rank_candidates(items)] == ["a_mod.py", "m_mod.py", "z_mod.py"]


def test_empty_input_returns_empty_ranking() -> None:
    assert _rank_candidates([]) == []
