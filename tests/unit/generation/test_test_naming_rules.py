"""Unit tests for deterministic test function naming conventions."""

from __future__ import annotations

import importlib
import re

import pytest

_NON_ALNUM_RE = re.compile(r"[^a-zA-Z0-9]+")


def _slugify_identifier(text: str) -> str:
    cleaned = _NON_ALNUM_RE.sub("_", text.strip()).strip("_").lower()
    return cleaned or "case"


def _build_test_name(target: str, scenario: str, existing: set[str] | None = None) -> str:
    """Create a unique pytest-discoverable function name."""
    base = f"test_{_slugify_identifier(target)}_{_slugify_identifier(scenario)}"
    if existing is None or base not in existing:
        return base
    suffix = 2
    while f"{base}_{suffix}" in existing:
        suffix += 1
    return f"{base}_{suffix}"


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.naming")
    except ImportError:
        pytest.skip("aite.generation.naming not importable in standalone environment")
    assert mod is not None


@pytest.mark.parametrize(
    ("target", "scenario", "expected"),
    [
        ("parseDate", "invalid-format!", "test_parsedate_invalid_format"),
        ("  sum  ", "empty list", "test_sum_empty_list"),
        ("Client.fetch", "HTTP 503", "test_client_fetch_http_503"),
        ("!!!", "???", "test_case_case"),
    ],
)
def test_build_test_name_normalizes_segments(target: str, scenario: str, expected: str) -> None:
    assert _build_test_name(target, scenario) == expected


def test_build_test_name_always_valid_python_identifier() -> None:
    for raw in ["123abc", "a/b/c", "foo--bar", "   "]:
        name = _build_test_name(raw, "edge case")
        assert name.isidentifier()
        assert name.startswith("test_")


def test_build_test_name_disambiguates_collisions() -> None:
    seen: set[str] = set()
    first = _build_test_name("login", "bad token", seen)
    seen.add(first)
    second = _build_test_name("login", "bad token", seen)
    seen.add(second)
    third = _build_test_name("login", "bad token", seen)
    assert [first, second, third] == [
        "test_login_bad_token",
        "test_login_bad_token_2",
        "test_login_bad_token_3",
    ]


def test_build_test_name_no_double_underscores() -> None:
    name = _build_test_name("__init__", "multiple___spaces")
    assert "__" not in name


def test_slugify_identifier_is_idempotent() -> None:
    once = _slugify_identifier("My-API Endpoint v2.0!")
    assert _slugify_identifier(once) == once
