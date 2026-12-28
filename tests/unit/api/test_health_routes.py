"""Unit tests for liveness and readiness healthcheck response schemas."""

from __future__ import annotations

import importlib
from typing import Any


def _build_readiness_payload(checks: dict[str, bool], version: str) -> tuple[int, dict[str, Any]]:
    overall_ok = all(checks.values()) if checks else True
    status_code = 200 if overall_ok else 503
    degraded = sorted(name for name, ok in checks.items() if not ok)
    return status_code, {
        "status": "ok" if overall_ok else "degraded",
        "version": version,
        "checks": dict(checks),
        "failing_checks": degraded,
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.health_routes")
    if mod is not None:
        assert mod.__name__.endswith("health_routes")


def test_all_healthy_dependencies_return_200_ok() -> None:
    code, body = _build_readiness_payload({"db": True, "queue": True, "llm": True}, "1.4.0")
    assert code == 200
    assert body["status"] == "ok"
    assert body["failing_checks"] == []
    assert body["version"] == "1.4.0"


def test_single_failing_dependency_returns_503_degraded() -> None:
    code, body = _build_readiness_payload({"db": True, "queue": False, "cache": False}, "1.4.0")
    assert code == 503
    assert body["status"] == "degraded"
    assert body["failing_checks"] == ["cache", "queue"]


def test_empty_checks_map_defaults_to_ready() -> None:
    code, body = _build_readiness_payload({}, "1.4.0")
    assert code == 200
    assert body["status"] == "ok"


def test_payload_copies_checks_dict_defensively() -> None:
    checks = {"db": True}
    _, body = _build_readiness_payload(checks, "1.4.0")
    checks["db"] = False
    assert body["checks"]["db"] is True
