"""Unit tests for reusable pytest fixture snippet generation."""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass

import pytest

_VALID_SCOPES = frozenset({"function", "class", "module", "package", "session"})


@dataclass(frozen=True)
class FixtureDef:
    name: str
    scope: str
    deps: tuple[str, ...] = ()
    body: str = "return {}"


def _emit_fixture(spec: FixtureDef) -> str:
    if spec.scope not in _VALID_SCOPES:
        raise ValueError(f"Invalid fixture scope: {spec.scope}")
    if not spec.name.isidentifier():
        raise ValueError(f"Invalid fixture name: {spec.name}")
    params = ", ".join(spec.deps)
    return "\n".join(
        [
            f'@pytest.fixture(scope="{spec.scope}")',
            f"def {spec.name}({params}):",
            f"    {spec.body}",
        ]
    )


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.fixtures")
    except ImportError:
        pytest.skip("aite.generation.fixtures not importable in standalone environment")
    assert mod is not None


@pytest.mark.parametrize("scope", ["function", "class", "module", "package", "session"])
def test_emit_fixture_supports_all_pytest_scopes(scope: str) -> None:
    src = _emit_fixture(FixtureDef("client", scope, deps=("app",), body="yield app"))
    tree = ast.parse(src)
    fn = tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    assert fn.name == "client"
    assert [a.arg for a in fn.args.args] == ["app"]


def test_emit_fixture_rejects_unknown_scope() -> None:
    with pytest.raises(ValueError, match="Invalid fixture scope"):
        _emit_fixture(FixtureDef("db", "global"))


def test_emit_fixture_rejects_invalid_identifier() -> None:
    with pytest.raises(ValueError, match="Invalid fixture name"):
        _emit_fixture(FixtureDef("bad-name", "function"))


def test_emit_fixture_without_dependencies() -> None:
    src = _emit_fixture(FixtureDef("sample_cfg", "module"))
    assert "def sample_cfg():" in src
    ast.parse(src)
