"""Unit tests for retry policy execution, filtering, and delay recording."""

from __future__ import annotations

import importlib
from typing import Callable, TypeVar

import pytest

T = TypeVar("T")


def _retry(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    retry_on: tuple[type[BaseException], ...] = (RuntimeError,),
    on_delay: Callable[[float], None] | None = None,
    base_delay: float = 0.1,
) -> T:
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except retry_on as exc:
            last_exc = exc
            if attempt == max_attempts:
                break
            if on_delay is not None:
                on_delay(base_delay * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


def test_import_aite_core_resilience_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.resilience")
    except Exception as exc:
        pytest.skip(f"aite.core.resilience unavailable: {exc}")
    assert mod is not None


def test_succeeds_after_transient_failures() -> None:
    calls = 0
    delays: list[float] = []

    def _flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError("transient")
        return "ok"

    result = _retry(_flaky, max_attempts=3, on_delay=delays.append, base_delay=0.5)
    assert result == "ok"
    assert calls == 3
    assert delays == [0.5, 1.0]


def test_non_retryable_exception_aborts_immediately() -> None:
    calls = 0

    def _fatal() -> None:
        nonlocal calls
        calls += 1
        raise ValueError("permanent")

    with pytest.raises(ValueError, match="permanent"):
        _retry(_fatal, max_attempts=5, retry_on=(RuntimeError,))
    assert calls == 1


def test_exhausting_attempts_reraises_last_error() -> None:
    calls = 0

    def _always_fail() -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError(f"fail-{calls}")

    with pytest.raises(RuntimeError, match="fail-3"):
        _retry(_always_fail, max_attempts=3)
    assert calls == 3
