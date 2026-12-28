"""Execution, coverage, flaky-tracking, and repair routes for `aite`."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from typing import Any, Dict, List, Optional

from aite.api.schemas import (
    CoverageModule,
    CoverageReport,
    FlakyTestEntry,
    RepairRequest,
    RepairSuggestion,
    RunRequest,
    RunResponse,
    TestFailure,
    dump_model,
)

try:
    from fastapi import APIRouter, HTTPException

    FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover
    APIRouter = None  # type: ignore[assignment]
    HTTPException = None  # type: ignore[assignment]
    FASTAPI_AVAILABLE = False

_RUNS: Dict[str, Dict[str, Any]] = {}
_COVERAGE: Dict[str, Dict[str, Any]] = {}
_FLAKY: List[Dict[str, Any]] = [
    dump_model(
        FlakyTestEntry(
            test_name="tests/test_execution.py::test_timeout_retry",
            flake_rate=0.14,
            runs_observed=42,
            last_seen="2026-12-27T18:30:00Z",
            quarantined=False,
        )
    ),
    dump_model(
        FlakyTestEntry(
            test_name="tests/test_integrations_api.py::test_concurrent_rate_limit",
            flake_rate=0.22,
            runs_observed=31,
            last_seen="2026-12-28T01:12:00Z",
            quarantined=True,
        )
    ),
]


def execute_run(request: RunRequest) -> Dict[str, Any]:
    """Record a simulated or orchestrated sharded test execution run."""
    run_id = f"run-{uuid.uuid4().hex[:10]}"
    total = max(12, len(request.targets) * 4) if request.targets else 48
    failed = 1 if "fail" in request.command.lower() else 0
    flaky = 1 if request.retries > 0 else 0
    passed = max(0, total - failed)

    failures: List[TestFailure] = []
    if failed:
        failures.append(
            TestFailure(
                test_name="tests/test_core.py::test_boundary_condition",
                error_type="AssertionError",
                message="Expected status 200 but received 500",
                cluster_id="cluster-assert-500",
                suggested_fix="Guard empty payload before indexing field `items`.",
            )
        )

    duration_ms = round(1850.0 / max(1, request.shards) + total * 12.5, 2)
    coverage_pct = 86.4 if failed == 0 else 81.2

    run_payload = dump_model(
        RunResponse(
            run_id=run_id,
            status="failed" if failed else "completed",
            total=total,
            passed=passed,
            failed=failed,
            flaky=flaky,
            duration_ms=duration_ms,
            coverage_pct=coverage_pct,
            failures=failures,
        )
    )
    _RUNS[run_id] = run_payload

    cov_report = CoverageReport(
        run_id=run_id,
        overall_line_pct=coverage_pct,
        overall_branch_pct=round(coverage_pct - 5.1, 2),
        modules=[
            CoverageModule(module="aite.api.app", line_coverage=91.2, branch_coverage=85.0, uncovered_lines=[118, 122]),
            CoverageModule(module="aite.api.middleware", line_coverage=88.5, branch_coverage=82.4, uncovered_lines=[94]),
            CoverageModule(module="aite.eval.metrics", line_coverage=84.0, branch_coverage=78.9, uncovered_lines=[63, 71, 88]),
        ],
    )
    _COVERAGE[run_id] = dump_model(cov_report)
    return run_payload


def list_runs(limit: int = 20) -> List[Dict[str, Any]]:
    """Return the most recent test execution runs."""
    items = list(_RUNS.values())
    return items[-max(1, limit) :][::-1]


def get_run(run_id: str) -> Optional[Dict[str, Any]]:
    return _RUNS.get(run_id)


def get_coverage(run_id: str) -> Optional[Dict[str, Any]]:
    return _COVERAGE.get(run_id)


def list_flaky_tests() -> List[Dict[str, Any]]:
    return list(_FLAKY)


def suggest_repair(request: RepairRequest) -> Dict[str, Any]:
    """Produce a deterministic patch diff and rationale for a failing test."""
    digest = hashlib.sha256(f"{request.run_id}:{request.test_name}".encode("utf-8")).hexdigest()[:8]
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
    patch_diff = (
        f"--- a/{request.test_name.split('::')[0]}\n"
        f"+++ b/{request.test_name.split('::')[0]}\n"
        f"@@ -1,3 +1,5 @@\n"
        f"-    assert response.status_code == 200\n"
        f"+    # Auto-repair {digest} ({timestamp})\n"
        f"+    assert response.status_code in (200, 201)\n"
    )
    rationale = (
        f"Failure '{request.error_message[:120]}' indicates a status/assertion mismatch. "
        "Verify expected return contract or mock fixture state before applying patch."
    )
    return dump_model(
        RepairSuggestion(
            repair_id=f"rep-{digest}",
            run_id=request.run_id,
            test_name=request.test_name,
            confidence=0.78,
            patch_diff=patch_diff,
            rationale=rationale,
        )
    )


def register_run_routes(app: Any, prefix: str = "/api/v1") -> None:
    """Register run, coverage, flaky, and repair routes on the app."""
    if FASTAPI_AVAILABLE and APIRouter is not None and hasattr(app, "include_router"):
        router = APIRouter(prefix=prefix, tags=["runs"])

        @router.post("/runs")
        async def api_execute_run(request: RunRequest) -> Dict[str, Any]:
            return execute_run(request)

        @router.get("/runs")
        async def api_list_runs(limit: int = 20) -> List[Dict[str, Any]]:
            return list_runs(limit=limit)

        @router.get("/runs/{run_id}")
        async def api_get_run(run_id: str) -> Dict[str, Any]:
            run = get_run(run_id)
            if run is None:
                raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
            return run

        @router.get("/coverage/{run_id}")
        async def api_get_coverage(run_id: str) -> Dict[str, Any]:
            report = get_coverage(run_id)
            if report is None:
                raise HTTPException(status_code=404, detail=f"Coverage report not found: {run_id}")
            return report

        @router.get("/flaky")
        async def api_list_flaky() -> List[Dict[str, Any]]:
            return list_flaky_tests()

        @router.post("/repair")
        async def api_suggest_repair(request: RepairRequest) -> Dict[str, Any]:
            return suggest_repair(request)

        app.include_router(router)
        return

    app.add_route("POST", f"{prefix}/runs", lambda payload: execute_run(RunRequest(**payload)))
    app.add_route("GET", f"{prefix}/runs", lambda limit=20: list_runs(limit=limit))
    app.add_route("GET", f"{prefix}/flaky", list_flaky_tests)
    app.add_route("POST", f"{prefix}/repair", lambda payload: suggest_repair(RepairRequest(**payload)))
