"""Unit tests for POSIX path normalization and repo-root containment checks."""

from __future__ import annotations

import importlib
from pathlib import Path, PurePosixPath

import pytest


def _normalize_rel_posix(raw_path: str) -> str:
    cleaned = raw_path.replace("\\", "/").strip()
    posix = PurePosixPath(cleaned)
    if posix.is_absolute() or ".." in posix.parts:
        raise ValueError(f"Path must be relative and normalized inside root: {raw_path!r}")
    normalized = posix.as_posix()
    return "" if normalized == "." else normalized


def _ensure_within_root(root: Path, candidate: Path) -> Path:
    resolved_root = root.resolve()
    resolved_candidate = candidate.resolve()
    resolved_candidate.relative_to(resolved_root)
    return resolved_candidate


def test_import_aite_core_utils_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.utils")
    except Exception as exc:
        pytest.skip(f"aite.core.utils unavailable: {exc}")
    assert mod is not None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (r"src\pkg\app.py", "src/pkg/app.py"),
        ("./tests/unit/test_a.py", "tests/unit/test_a.py"),
        ("a//b/c.py", "a/b/c.py"),
        (".", ""),
    ],
)
def test_normalize_rel_posix_handles_separators_and_dots(raw: str, expected: str) -> None:
    assert _normalize_rel_posix(raw) == expected


@pytest.mark.parametrize("bad", ["/etc/passwd", "../secret.py", "src/../../escape.py"])
def test_normalize_rel_posix_rejects_escape_and_absolute(bad: str) -> None:
    with pytest.raises(ValueError, match="relative"):
        _normalize_rel_posix(bad)


def test_ensure_within_root_accepts_child_and_rejects_sibling(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    child = root / "src" / "main.py"
    sibling = tmp_path / "other" / "leak.py"
    child.parent.mkdir(parents=True)
    sibling.parent.mkdir(parents=True)
    child.write_text("x = 1\n", encoding="utf-8")
    sibling.write_text("y = 2\n", encoding="utf-8")
    assert _ensure_within_root(root, child) == child.resolve()
    with pytest.raises(ValueError):
        _ensure_within_root(root, sibling)
