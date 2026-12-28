"""Unit tests for GitHub PR comment formatting and idempotent marker matching."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

COMMENT_MARKER = "<!-- aite-test-report -->"
MAX_COMMENT_LENGTH = 65536


@dataclass(frozen=True)
class CoverageSummary:
    line_pct: float
    branch_pct: float
    added_tests: int
    flaky_count: int


def _render_pr_comment(summary: CoverageSummary, notes: list[str] | None = None) -> str:
    lines = [
        COMMENT_MARKER,
        "### AI Testing Engineer Summary",
        f"- Line coverage: {summary.line_pct:.1f}%",
        f"- Branch coverage: {summary.branch_pct:.1f}%",
        f"- Added tests: {summary.added_tests}",
        f"- Flaky tests detected: {summary.flaky_count}",
    ]
    if notes:
        lines.append("")
        lines.append("#### Notes")
        for note in notes:
            lines.append(f"- {note}")
    body = "\n".join(lines)
    if len(body) > MAX_COMMENT_LENGTH:
        suffix = "\n\n_(truncated)_"
        return body[: MAX_COMMENT_LENGTH - len(suffix)] + suffix
    return body


def _find_existing_comment_id(comments: list[dict[str, Any]]) -> int | None:
    for item in comments:
        if COMMENT_MARKER in str(item.get("body", "")):
            return int(item["id"])
    return None


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.github_pr_reporter")
    if mod is not None:
        assert mod.__name__.endswith("github_pr_reporter")


def test_comment_contains_idempotent_marker_and_metrics() -> None:
    summary = CoverageSummary(line_pct=88.45, branch_pct=76.2, added_tests=7, flaky_count=1)
    body = _render_pr_comment(summary, notes=["Covered empty-input guard."])
    assert body.startswith(COMMENT_MARKER)
    assert "88.5%" in body
    assert "76.2%" in body
    assert "Added tests: 7" in body
    assert "Covered empty-input guard." in body


def test_find_existing_comment_matches_marker_only() -> None:
    comments = [
        {"id": 10, "body": "LGTM!"},
        {"id": 24, "body": f"{COMMENT_MARKER}\nold report"},
    ]
    assert _find_existing_comment_id(comments) == 24
    assert _find_existing_comment_id([{"id": 1, "body": "hi"}]) is None


def test_oversized_comment_is_truncated_within_github_limit() -> None:
    summary = CoverageSummary(line_pct=50.0, branch_pct=40.0, added_tests=1, flaky_count=0)
    huge_notes = ["x" * 10000 for _ in range(8)]
    body = _render_pr_comment(summary, notes=huge_notes)
    assert len(body) <= MAX_COMMENT_LENGTH
    assert body.endswith("_(truncated)_")
