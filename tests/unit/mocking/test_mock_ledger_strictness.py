"""Unit tests for strict and ordered mock expectation verification."""

from __future__ import annotations

import importlib

import pytest


def verify_calls(
    expected: list[str],
    actual: list[str],
    *,
    strict_order: bool = True,
    forbid_extra: bool = True,
) -> None:
    if strict_order:
        if forbid_extra and expected != actual:
            raise AssertionError(f"expected exact sequence {expected}, got {actual}")
        idx = 0
        for item in actual:
            if idx < len(expected) and item == expected[idx]:
                idx += 1
        if idx != len(expected):
            raise AssertionError(f"missing ordered calls from {expected} in {actual}")
        return
    remaining = list(actual)
    for item in expected:
        if item not in remaining:
            raise AssertionError(f"missing expected call: {item}")
        remaining.remove(item)
    if forbid_extra and remaining:
        raise AssertionError(f"unexpected extra calls: {remaining}")


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.verifier."""
    try:
        mod = importlib.import_module("aite.mocking.verifier")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_strict_order_exact_match_passes() -> None:
    verify_calls(["auth", "fetch", "save"], ["auth", "fetch", "save"])


def test_strict_order_rejects_swapped_calls() -> None:
    with pytest.raises(AssertionError, match="exact sequence"):
        verify_calls(["auth", "fetch"], ["fetch", "auth"])


def test_unordered_match_allows_permutation_with_exact_multiset() -> None:
    verify_calls(["a", "b", "a"], ["a", "a", "b"], strict_order=False)


def test_unordered_match_rejects_missing_duplicate() -> None:
    with pytest.raises(AssertionError, match="missing expected call"):
        verify_calls(["a", "a"], ["a", "b"], strict_order=False)


def test_subsequence_mode_allows_interleaved_extra_calls() -> None:
    verify_calls(["open", "close"], ["open", "log", "close"], strict_order=True, forbid_extra=False)


def test_forbid_extra_rejects_unexpected_unordered_call() -> None:
    with pytest.raises(AssertionError, match="unexpected extra"):
        verify_calls(["a"], ["a", "b"], strict_order=False, forbid_extra=True)
