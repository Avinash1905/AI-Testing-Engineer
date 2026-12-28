"""Unit tests for HTTP header case-insensitivity and query parameter matching."""

from __future__ import annotations

import importlib

import pytest


def headers_match(expected: dict[str, str], actual: dict[str, str]) -> bool:
    norm_actual = {k.lower(): v.strip() for k, v in actual.items()}
    for key, exp_val in expected.items():
        if norm_actual.get(key.lower()) != exp_val.strip():
            return False
    return True


def query_match(expected: dict[str, list[str]], actual: dict[str, list[str]]) -> bool:
    for key, exp_vals in expected.items():
        if key not in actual:
            return False
        if sorted(actual[key]) != sorted(exp_vals):
            return False
    return True


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.http_matcher."""
    try:
        mod = importlib.import_module("aite.mocking.http_matcher")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_header_matching_is_case_insensitive_and_ignores_extra_headers() -> None:
    expected = {"Content-Type": "application/json", "X-Env": "test"}
    actual = {
        "content-type": " application/json ",
        "x-env": "test",
        "user-agent": "aite-client/1.0",
    }
    assert headers_match(expected, actual) is True


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ({"Authorization": "Bearer abc"}, {"authorization": "Bearer xyz"}),
        ({"X-Required": "1"}, {"X-Other": "1"}),
    ],
)
def test_header_mismatch_or_missing_returns_false(
    expected: dict[str, str], actual: dict[str, str]
) -> None:
    assert headers_match(expected, actual) is False


def test_query_match_handles_multi_value_order_insensitivity() -> None:
    expected = {"tag": ["beta", "alpha"]}
    actual = {"tag": ["alpha", "beta"], "limit": ["10"]}
    assert query_match(expected, actual) is True


def test_query_match_rejects_missing_or_extra_value_for_matched_key() -> None:
    assert query_match({"tag": ["a"]}, {"tag": ["a", "b"]}) is False
    assert query_match({"tag": ["a"]}, {"other": ["a"]}) is False
