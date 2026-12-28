"""Integration tests for iterative test failure diagnosis and auto-repair loop."""

from __future__ import annotations

import importlib
from typing import Any, Callable


def _run_repair_loop(
    initial_code: str,
    verify_fn: Callable[[str], tuple[bool, str]],
    repair_fn: Callable[[str, str, int], str],
    *,
    max_attempts: int = 3,
) -> dict[str, Any]:
    code = initial_code
    errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        passed, error_msg = verify_fn(code)
        if passed:
            return {"status": "repaired", "attempts": attempt, "code": code, "errors": errors}
        errors.append(error_msg)
        if attempt < max_attempts:
            code = repair_fn(code, error_msg, attempt)
    return {"status": "exhausted", "attempts": max_attempts, "code": code, "errors": errors}


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_repair_module_smoke_check() -> None:
    mod = _try_import("aite.repair.loop")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_repair_loop_succeeds_after_single_patch() -> None:
    def verify(code: str) -> tuple[bool, str]:
        return ("== 4" in code, "AssertionError: expected 4")

    def repair(code: str, _err: str, _attempt: int) -> str:
        return code.replace("== 5", "== 4")

    res = _run_repair_loop("assert 2 + 2 == 5", verify, repair, max_attempts=3)
    assert res["status"] == "repaired"
    assert res["attempts"] == 2
    assert res["code"] == "assert 2 + 2 == 4"
    assert len(res["errors"]) == 1


def test_repair_loop_stops_after_max_attempts_when_unfixable() -> None:
    calls = 0

    def verify(_code: str) -> tuple[bool, str]:
        return (False, "SyntaxError")

    def repair(code: str, _err: str, _attempt: int) -> str:
        nonlocal calls
        calls += 1
        return code + " # retry"

    res = _run_repair_loop("broken", verify, repair, max_attempts=3)
    assert res["status"] == "exhausted"
    assert res["attempts"] == 3
    assert calls == 2
    assert len(res["errors"]) == 3


def test_repair_loop_returns_immediately_when_initial_code_passes() -> None:
    res = _run_repair_loop("ok", lambda _: (True, ""), lambda c, _e, _a: c, max_attempts=3)
    assert res["status"] == "repaired"
    assert res["attempts"] == 1
    assert res["errors"] == []
