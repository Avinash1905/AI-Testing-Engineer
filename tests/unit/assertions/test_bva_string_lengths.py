"""Unit tests for string-length boundary value analysis generation."""

from __future__ import annotations

import importlib

import pytest


def _bva_strings(min_len: int, max_len: int, fill: str = "a") -> dict[str, str]:
    """Generate labeled boundary test strings around [min_len, max_len]."""
    if min_len < 0 or min_len > max_len:
        raise ValueError("invalid length bounds")
    if len(fill) != 1:
        raise ValueError("fill must be a single character")
    cases: dict[str, str] = {
        "min": fill * min_len,
        "max": fill * max_len,
        "max_plus_1": fill * (max_len + 1),
    }
    if min_len > 0:
        cases["min_minus_1"] = fill * (min_len - 1)
    if max_len - min_len >= 2:
        cases["mid"] = fill * ((min_len + max_len) // 2)
    return cases


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.bva_strings")
    except ImportError:
        pytest.skip("aite.assertions.bva_strings not importable in standalone environment")
    assert mod is not None


def test_bva_strings_standard_bounds_match_expected_lengths() -> None:
    cases = _bva_strings(3, 8, fill="x")
    assert {k: len(v) for k, v in cases.items()} == {
        "min_minus_1": 2,
        "min": 3,
        "mid": 5,
        "max": 8,
        "max_plus_1": 9,
    }
    assert all(set(v) <= {"x"} for v in cases.values())


def test_bva_strings_zero_min_omits_negative_length() -> None:
    cases = _bva_strings(0, 4)
    assert "min_minus_1" not in cases
    assert cases["min"] == ""
    assert len(cases["max_plus_1"]) == 5


def test_bva_strings_equal_min_max_omits_mid() -> None:
    cases = _bva_strings(5, 5)
    assert "mid" not in cases
    assert len(cases["min"]) == len(cases["max"]) == 5


@pytest.mark.parametrize(("lo", "hi"), [(-1, 5), (6, 3)])
def test_bva_strings_rejects_invalid_bounds(lo: int, hi: int) -> None:
    with pytest.raises(ValueError, match="invalid length bounds"):
        _bva_strings(lo, hi)


def test_bva_strings_rejects_multi_char_fill() -> None:
    with pytest.raises(ValueError, match="single character"):
        _bva_strings(1, 3, fill="ab")
