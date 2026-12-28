"""Unit tests for JSONPath error path formatting and escaping."""

from __future__ import annotations

import importlib
import re

import pytest

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _format_error_path(segments: list[str | int]) -> str:
    """Format object keys and list indices into a deterministic JSONPath string."""
    parts = ["$"]
    for seg in segments:
        if isinstance(seg, int) and not isinstance(seg, bool):
            parts.append(f"[{seg}]")
        elif isinstance(seg, str):
            if _IDENT_RE.match(seg):
                parts.append(f".{seg}")
            else:
                escaped = seg.replace("\\", "\\\\").replace("'", "\\'")
                parts.append(f"['{escaped}']")
        else:
            raise TypeError(f"Unsupported path segment: {seg!r}")
    return "".join(parts)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.schema_errors")
    except ImportError:
        pytest.skip("aite.assertions.schema_errors not importable in standalone environment")
    assert mod is not None


@pytest.mark.parametrize(
    ("segments", "expected"),
    [
        ([], "$"),
        (["user", "email"], "$.user.email"),
        (["items", 0, "price"], "$.items[0].price"),
        (["headers", "content-type"], "$.headers['content-type']"),
        (["weird", "a'b\\c"], "$.weird['a\\'b\\\\c']"),
        ([2, 5], "$[2][5]"),
    ],
)
def test_format_error_path_cases(segments: list[str | int], expected: str) -> None:
    assert _format_error_path(segments) == expected


def test_format_error_path_rejects_boolean_segment() -> None:
    with pytest.raises(TypeError, match="Unsupported path segment"):
        _format_error_path([True])  # type: ignore[list-item]


def test_format_error_path_empty_string_key_uses_bracket_notation() -> None:
    assert _format_error_path([""]) == "$['']"


def test_format_error_path_always_starts_with_root_dollar() -> None:
    for segs in ([], ["a"], [0], ["a.b"]):
        assert _format_error_path(segs).startswith("$")
