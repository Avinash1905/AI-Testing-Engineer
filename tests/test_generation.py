"""Tests for test suite generation and snapshot retrieval."""

from __future__ import annotations

import ast
from pathlib import Path

from aite.api.routes_generate import generate_test_suite, get_generation, scan_repository
from aite.api.schemas import GenerateRequest, ScanRequest


def test_generate_pytest_suite_produces_valid_python(sample_repo: Path) -> None:
    scan = scan_repository(ScanRequest(repo_path=str(sample_repo)))
    result = generate_test_suite(
        GenerateRequest(
            repo_path=str(sample_repo),
            scan_id=scan["scan_id"],
            framework="pytest",
            include_edge_cases=True,
            max_tests_per_target=3,
        )
    )
    assert result["framework"] == "pytest"
    assert len(result["tests"]) >= 1
    for tc in result["tests"]:
        ast.parse(tc["code"])
        assert "edge-case" in tc["tags"]
    assert get_generation(result["generation_id"]) == result


def test_generate_vitest_suite_syntax_shape() -> None:
    result = generate_test_suite(
        GenerateRequest(
            repo_path=".",
            targets=["Dashboard"],
            framework="vitest",
            include_edge_cases=False,
        )
    )
    assert result["framework"] == "vitest"
    assert len(result["tests"]) == 1
    code = result["tests"][0]["code"]
    assert "describe('Dashboard'" in code
    assert result["tests"][0]["file_path"].endswith(".test.ts")


def test_generate_deterministic_test_id() -> None:
    req = GenerateRequest(repo_path=".", targets=["billing.charge"], framework="pytest")
    first = generate_test_suite(req)
    second = generate_test_suite(req)
    assert first["tests"][0]["test_id"] == second["tests"][0]["test_id"]
    assert first["generation_id"] != second["generation_id"]
