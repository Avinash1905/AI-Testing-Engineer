"""Tests for repository discovery and AST scanning."""

from __future__ import annotations

from pathlib import Path

from aite.api.routes_generate import _cyclomatic_complexity, get_scan, scan_repository
from aite.api.schemas import ScanRequest


def test_scan_repository_discovers_classes_and_functions(sample_repo: Path) -> None:
    payload = scan_repository(ScanRequest(repo_path=str(sample_repo)))
    assert payload["files_scanned"] >= 2
    names = {u["name"] for u in payload["units"]}
    assert "Calculator" in names
    assert "add" in names
    assert "divide" in names
    assert get_scan(payload["scan_id"]) == payload


def test_scan_repository_handles_nonexistent_path(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    payload = scan_repository(ScanRequest(repo_path=str(missing)))
    assert payload["files_scanned"] == 0
    assert payload["units"] == []
    assert payload["coverage_estimate"] == 0.0


def test_cyclomatic_complexity_counts_branches() -> None:
    import ast

    source = (
        "def f(x, y):\n"
        "    if x and y:\n"
        "        for i in range(x):\n"
        "            if i % 2 == 0:\n"
        "                return i\n"
        "    return 0\n"
    )
    func_node = ast.parse(source).body[0]
    assert _cyclomatic_complexity(func_node) >= 4
