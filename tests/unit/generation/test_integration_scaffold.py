"""Unit tests for integration test scaffolding and dependency markers."""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class IntegrationSpec:
    name: str
    services: tuple[str, ...]
    timeout_s: int = 30


def _build_integration_scaffold(spec: IntegrationSpec) -> str:
    """Render an integration test scaffold with markers and timeout guard."""
    if spec.timeout_s <= 0:
        raise ValueError("timeout_s must be positive")
    svc_list = ", ".join(repr(s) for s in spec.services)
    lines = [
        "import pytest",
        "",
        "",
        "@pytest.mark.integration",
        f"def test_{spec.name}() -> None:",
        f"    services = [{svc_list}]",
        f"    timeout_s = {spec.timeout_s}",
        "    assert timeout_s > 0",
        "    assert len(services) == " + str(len(spec.services)),
    ]
    return "\n".join(lines) + "\n"


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.integration")
    except ImportError:
        pytest.skip("aite.generation.integration not importable in standalone environment")
    assert mod is not None


def test_scaffold_parses_and_includes_integration_marker() -> None:
    spec = IntegrationSpec("checkout_flow", ("postgres", "redis"), timeout_s=45)
    source = _build_integration_scaffold(spec)
    tree = ast.parse(source)
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef))
    assert func.name == "test_checkout_flow"
    assert len(func.decorator_list) == 1
    assert "postgres" in source and "redis" in source
    assert "timeout_s = 45" in source


def test_scaffold_rejects_non_positive_timeout() -> None:
    with pytest.raises(ValueError, match="positive"):
        _build_integration_scaffold(IntegrationSpec("bad", ("db",), timeout_s=0))


def test_scaffold_supports_zero_external_services() -> None:
    source = _build_integration_scaffold(IntegrationSpec("local_pipeline", ()))
    ast.parse(source)
    assert "services = []" in source
    assert "assert len(services) == 0" in source


def test_scaffold_escapes_service_names_with_repr() -> None:
    source = _build_integration_scaffold(IntegrationSpec("quoted", ("svc-1", "queue:main")))
    ast.parse(source)
    assert "'svc-1'" in source
    assert "'queue:main'" in source
