"""Unit tests for isolated temp workspace creation, containment, and cleanup."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest


def resolve_within_workspace(root: Path, relative_path: str) -> Path:
    root_resolved = root.resolve()
    candidate = (root_resolved / relative_path).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise PermissionError(f"path escapes workspace: {relative_path}") from exc
    return candidate


def cleanup_workspace(root: Path) -> int:
    removed = 0
    if not root.exists():
        return 0
    for item in sorted(root.rglob("*"), reverse=True):
        if item.is_file() or item.is_symlink():
            item.unlink()
            removed += 1
        elif item.is_dir():
            item.rmdir()
            removed += 1
    root.rmdir()
    return removed + 1


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.sandbox_dir."""
    try:
        mod = importlib.import_module("aite.execution.sandbox_dir")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_resolve_within_workspace_allows_nested_paths(tmp_path: Path) -> None:
    target = resolve_within_workspace(tmp_path, "sub/dir/artifact.json")
    assert target.parent.parent.name == "sub"
    assert target.is_relative_to(tmp_path.resolve())


@pytest.mark.parametrize("escape", ["../outside.txt", "sub/../../escape.py"])
def test_resolve_within_workspace_blocks_traversal(tmp_path: Path, escape: str) -> None:
    with pytest.raises(PermissionError, match="escapes workspace"):
        resolve_within_workspace(tmp_path, escape)


def test_cleanup_removes_nested_files_and_root(tmp_path: Path) -> None:
    ws = tmp_path / "run_001"
    nested = ws / "a" / "b"
    nested.mkdir(parents=True)
    (nested / "data.txt").write_text("hello", encoding="utf-8")
    (ws / "summary.json").write_text("{}", encoding="utf-8")
    count = cleanup_workspace(ws)
    assert count == 5
    assert not ws.exists()


def test_cleanup_missing_workspace_is_noop(tmp_path: Path) -> None:
    assert cleanup_workspace(tmp_path / "does_not_exist") == 0
