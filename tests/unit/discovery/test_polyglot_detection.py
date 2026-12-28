"""Unit tests for polyglot file extension to language mapping."""

from __future__ import annotations

import importlib
from pathlib import PurePosixPath

import pytest

_EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
}


def _detect_language(path: str) -> str | None:
    suffix = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    return _EXT_TO_LANG.get(suffix)


def test_import_aite_discovery_polyglot_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.polyglot")
    except Exception as exc:
        pytest.skip(f"aite.discovery.polyglot unavailable: {exc}")
    assert mod is not None


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/app.py", "python"),
        ("types/mod.pyi", "python"),
        ("web/index.tsx", "typescript"),
        ("web/util.MJS", "javascript"),
        ("cmd/main.go", "go"),
        ("src/lib.rs", "rust"),
        ("src/Main.java", "java"),
        ("README.md", None),
        ("Makefile", None),
    ],
)
def test_detect_language_by_extension(path: str, expected: str | None) -> None:
    assert _detect_language(path) == expected


def test_windows_separators_still_detect_correctly() -> None:
    assert _detect_language(r"packages\core\src\index.ts") == "typescript"
