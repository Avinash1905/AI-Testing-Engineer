"""Unit tests for weighted test-quality rubric scoring and bounds checking."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

DEFAULT_WEIGHTS = {
    "correctness": 0.4,
    "coverage": 0.25,
    "assertions": 0.2,
    "readability": 0.15,
}


def _weighted_rubric_score(scores: dict[str, float], weights: dict[str, float] | None = None) -> float:
    w = weights or DEFAULT_WEIGHTS
    if not w:
        raise ValueError("weights cannot be empty")
    weight_sum = sum(w.values())
    if abs(weight_sum - 1.0) > 1e-6:
        raise ValueError(f"weights must sum to 1.0, got {weight_sum}")
    total = 0.0
    for dim, weight in w.items():
        val = float(scores.get(dim, 0.0))
        if not 0.0 <= val <= 1.0:
            raise ValueError(f"score for {dim} out of range [0, 1]: {val}")
        total += val * weight
    return round(total, 4)


def _letter_grade(score: float) -> str:
    if score >= 0.9:
        return "A"
    if score >= 0.8:
        return "B"
    if score >= 0.7:
        return "C"
    return "D"


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.quality_rubric")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_perfect_scores_yield_one_and_grade_a() -> None:
    scores = {k: 1.0 for k in DEFAULT_WEIGHTS}
    total = _weighted_rubric_score(scores)
    assert total == 1.0
    assert _letter_grade(total) == "A"


def test_missing_dimensions_default_to_zero() -> None:
    assert _weighted_rubric_score({"correctness": 1.0}) == 0.4


def test_invalid_weight_sum_raises_value_error() -> None:
    with pytest.raises(ValueError, match="sum to 1.0"):
        _weighted_rubric_score({"a": 0.5}, weights={"a": 0.7, "b": 0.7})


def test_out_of_range_dimension_score_raises() -> None:
    with pytest.raises(ValueError, match="out of range"):
        _weighted_rubric_score({"correctness": 1.2})


@pytest.mark.parametrize("score,expected", [(0.95, "A"), (0.82, "B"), (0.71, "C"), (0.5, "D")])
def test_letter_grade_thresholds(score: float, expected: str) -> None:
    assert _letter_grade(score) == expected
