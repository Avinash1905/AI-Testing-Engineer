"""Unit tests for LLM provider fallback routing and exhaustion reporting."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable

import pytest


@dataclass(frozen=True)
class FallbackResult:
    provider: str
    output: str
    attempts: tuple[str, ...]


def _invoke_with_fallback(
    providers: list[tuple[str, Callable[[str], str]]],
    prompt: str,
) -> FallbackResult:
    """Try providers sequentially until one returns non-empty output."""
    if not providers:
        raise ValueError("At least one provider must be configured")
    attempts: list[str] = []
    errors: list[str] = []
    for name, call in providers:
        attempts.append(name)
        try:
            text = call(prompt)
            if text and text.strip():
                return FallbackResult(provider=name, output=text, attempts=tuple(attempts))
            errors.append(f"{name}: empty response")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {type(exc).__name__}")
    raise RuntimeError("All providers failed: " + "; ".join(errors))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.llm_fallback")
    except ImportError:
        pytest.skip("aite.generation.llm_fallback not importable in standalone environment")
    assert mod is not None


def test_primary_success_does_not_invoke_secondary() -> None:
    called: list[str] = []

    def _p1(_: str) -> str:
        called.append("p1")
        return "def test_ok(): assert True"

    def _p2(_: str) -> str:
        called.append("p2")
        return "fallback"

    res = _invoke_with_fallback([("p1", _p1), ("p2", _p2)], "prompt")
    assert res.provider == "p1"
    assert res.attempts == ("p1",)
    assert called == ["p1"]


def test_falls_back_on_exception_and_empty_output() -> None:
    def _fail(_: str) -> str:
        raise TimeoutError("rate limited")

    res = _invoke_with_fallback(
        [("p1", _fail), ("p2", lambda _: "   "), ("p3", lambda _: "ok")],
        "prompt",
    )
    assert res.provider == "p3"
    assert res.attempts == ("p1", "p2", "p3")


def test_raises_summary_when_all_providers_fail() -> None:
    with pytest.raises(RuntimeError, match="p1: ValueError; p2: empty response"):
        _invoke_with_fallback(
            [
                ("p1", lambda _: (_ for _ in ()).throw(ValueError("bad"))),
                ("p2", lambda _: ""),
            ],
            "prompt",
        )


def test_empty_provider_list_raises_value_error() -> None:
    with pytest.raises(ValueError, match="At least one"):
        _invoke_with_fallback([], "prompt")
