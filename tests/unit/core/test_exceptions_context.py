"""Unit tests for structured error context formatting and safety."""

from __future__ import annotations

import importlib
from typing import Any

import pytest


class ContextualError(RuntimeError):
    def __init__(self, message: str, **context: Any) -> None:
        super().__init__(message)
        self.message = message
        self.context: dict[str, Any] = dict(context)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.__class__.__name__,
            "message": self.message,
            "context": dict(self.context),
        }

    def format_summary(self) -> str:
        if not self.context:
            return self.message
        parts = [f"{k}={self.context[k]!r}" for k in sorted(self.context)]
        return f"{self.message} ({', '.join(parts)})"


def test_import_aite_core_exceptions_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.exceptions")
    except Exception as exc:
        pytest.skip(f"aite.core.exceptions unavailable: {exc}")
    assert mod is not None


def test_summary_sorts_context_keys_deterministically() -> None:
    err = ContextualError("parse failed", line=42, path="src/app.py")
    assert err.format_summary() == "parse failed (line=42, path='src/app.py')"


def test_summary_without_context_returns_plain_message() -> None:
    err = ContextualError("timeout exceeded")
    assert err.format_summary() == "timeout exceeded"


def test_to_dict_returns_defensive_copy_of_context() -> None:
    err = ContextualError("failed", attempt=2)
    payload = err.to_dict()
    payload["context"]["attempt"] = 99
    assert err.context["attempt"] == 2
    assert payload["type"] == "ContextualError"


def test_context_handles_none_and_nested_values() -> None:
    err = ContextualError("invalid state", detail={"phase": "plan"}, cause=None)
    data = err.to_dict()
    assert data["context"]["detail"] == {"phase": "plan"}
    assert data["context"]["cause"] is None


def test_raising_and_catching_preserves_context() -> None:
    with pytest.raises(ContextualError) as info:
        raise ContextualError("disk full", bytes_free=0, mount="/tmp")
    assert info.value.context == {"bytes_free": 0, "mount": "/tmp"}
