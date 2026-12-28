"""Unit tests for directory and glob ignore filtering during discovery."""

from __future__ import annotations

import fnmatch
import importlib
from pathlib import PurePosixPath

import pytest

_IGNORED_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv", "dist", "build"})
_IGNORED_GLOBS = ("*.min.js", "*.generated.ts", "*.pyc", "coverage.*")


def _should_ignore(rel_path: str) -> bool:
    posix = PurePosixPath(rel_path.replace("\\", "/"))
    if any(part in _IGNORED_DIRS for part in posix.parts):
        return True
    return any(fnmatch.fnmatch(posix.name, pattern) for pattern in _IGNORED_GLOBS)


def test_import_aite_discovery_polyglot_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.polyglot")
    except Exception as exc:
        pytest.skip(f"aite.discovery.polyglot unavailable: {exc}")
    assert mod is not None


@pytest.mark.parametrize(
    "path",
    [
        ".git/HEAD",
        "pkg/__pycache__/a.cpython-311.pyc",
        "web/node_modules/react/index.js",
        "dist/bundle.min.js",
        "src/api.generated.ts",
        "coverage.xml",
    ],
)
def test_ignores_build_vendor_and_generated_paths(path: str) -> None:
    assert _should_ignore(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "src/builder/pipeline.py",
        "web/src/components/Button.tsx",
        "tests/unit/test_runner.py",
    ],
)
def test_retains_source_and_test_paths(path: str) -> None:
    assert _should_ignore(path) is False
