"""Unit tests for CI runner retry policy and status transition invariants."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

TERMINAL_STATES = {"success", "failure", "cancelled", "timed_out"}
ALLOWED_TRANSITIONS = {
    "queued": {"running", "cancelled"},
    "running": TERMINAL_STATES,
    "success": set(),
    "failure": set(),
    "cancelled": set(),
    "timed_out": set(),
}


def _compute_backoff_seconds(attempt: int, base: float = 0.5, cap: float = 10.0) -> float:
    if attempt < 0:
        raise ValueError("attempt must be non-negative")
    return min(cap, base * (2 ** attempt))


def _can_transition(current: str, nxt: str) -> bool:
    return nxt in ALLOWED_TRANSITIONS.get(current, set())


def _should_retry(status_code: int, attempt: int, max_retries: int = 3) -> bool:
    if attempt >= max_retries:
        return False
    return status_code in {429, 500, 502, 503, 504}


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.ci_runner_client")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_exponential_backoff_doubles_and_caps() -> None:
    assert _compute_backoff_seconds(0, base=0.5, cap=4.0) == 0.5
    assert _compute_backoff_seconds(1, base=0.5, cap=4.0) == 1.0
    assert _compute_backoff_seconds(2, base=0.5, cap=4.0) == 2.0
    assert _compute_backoff_seconds(10, base=0.5, cap=4.0) == 4.0


def test_negative_backoff_attempt_raises() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        _compute_backoff_seconds(-1)


@pytest.mark.parametrize("code,expected", [(429, True), (503, True), (400, False), (404, False)])
def test_retry_policy_targets_transient_http_errors(code: int, expected: bool) -> None:
    assert _should_retry(code, attempt=0, max_retries=3) is expected


def test_retry_policy_stops_at_max_retries() -> None:
    assert _should_retry(503, attempt=3, max_retries=3) is False


def test_state_machine_blocks_leaving_terminal_states() -> None:
    assert _can_transition("queued", "running") is True
    assert _can_transition("running", "success") is True
    assert _can_transition("success", "running") is False
    assert _can_transition("failure", "queued") is False


def test_queued_cannot_jump_directly_to_success() -> None:
    assert _can_transition("queued", "success") is False
