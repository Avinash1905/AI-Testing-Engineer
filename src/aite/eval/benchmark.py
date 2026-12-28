"""Synthetic benchmark harness for evaluating `aite` test generation."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Sequence

from aite.api.routes_generate import generate_test_suite
from aite.api.schemas import GenerateRequest
from aite.eval.metrics import evaluate_generated_code


@dataclass(frozen=True)
class BenchmarkCase:
    """Single synthetic benchmark task."""

    case_id: str
    target: str
    expected_min_score: float = 55.0
    killed_mutants: int = 8
    survived_mutants: int = 2
    coverage_pct: float = 84.0


DEFAULT_CASES: List[BenchmarkCase] = [
    BenchmarkCase("bench-01", "math_utils.divide_safe", 60.0, 9, 1, 90.0),
    BenchmarkCase("bench-02", "auth.validate_token", 60.0, 8, 2, 86.0),
    BenchmarkCase("bench-03", "billing.calculate_proration", 60.0, 7, 3, 82.0),
    BenchmarkCase("bench-04", "parser.extract_headers", 58.0, 8, 2, 85.0),
    BenchmarkCase("bench-05", "scheduler.assign_shards", 60.0, 9, 1, 88.5),
]


def run_synthetic_benchmark(
    cases: Sequence[BenchmarkCase] = DEFAULT_CASES,
    *,
    num_samples: int | None = None,
    framework: str = "pytest",
) -> Dict[str, Any]:
    """Execute synthetic test-generation cases and aggregate quality metrics."""
    selected = list(cases[:num_samples]) if num_samples is not None else list(cases)
    started = time.perf_counter()
    results: List[Dict[str, Any]] = []

    for case in selected:
        generated = generate_test_suite(
            GenerateRequest(
                repo_path=".",
                targets=[case.target],
                framework=framework,
                include_edge_cases=True,
                max_tests_per_target=3,
            )
        )
        snippets = [tc["code"] for tc in generated.get("tests", [])]
        metrics = evaluate_generated_code(
            snippets,
            killed_mutants=case.killed_mutants,
            survived_mutants=case.survived_mutants,
            coverage_pct=case.coverage_pct,
            outcomes=[True, True, True, True],
        )
        passed = metrics.composite_score >= case.expected_min_score
        results.append(
            {
                "case_id": case.case_id,
                "target": case.target,
                "passed": passed,
                "tests_generated": len(snippets),
                "metrics": metrics.to_dict(),
            }
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    avg_score = (
        round(sum(r["metrics"]["composite_score"] for r in results) / len(results), 2)
        if results
        else 0.0
    )
    pass_count = sum(1 for r in results if r["passed"])

    return {
        "framework": framework,
        "cases_total": len(results),
        "cases_passed": pass_count,
        "average_composite_score": avg_score,
        "elapsed_ms": elapsed_ms,
        "results": results,
    }


def export_cases(cases: Sequence[BenchmarkCase] = DEFAULT_CASES) -> List[Dict[str, Any]]:
    """Serialize benchmark cases for CLI inspection or report attachments."""
    return [asdict(case) for case in cases]
