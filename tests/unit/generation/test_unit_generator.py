"""Unit tests for unit-test scaffold synthesis invariants."""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class FunctionSpec:
    name: str
    params: tuple[str, ...]
    returns: str = "None"
    raises: tuple[str, ...] = ()


def _synthesize_unit_file(module_path: str, spec: FunctionSpec) -> str:
    """Emit a syntactically valid pytest skeleton for a function spec."""
    args_comment = ", ".join(spec.params) if spec.params else "no args"
    lines = [
        f'"""Generated tests for {module_path}.{spec.name}."""',
        "",
        "import pytest",
        "",
        "",
        f"def test_{spec.name}_happy_path() -> None:",
        f"    # Parameters: {args_comment} -> {spec.returns}",
        "    assert True",
    ]
    for exc in spec.raises:
        lines.extend(
            [
                "",
                "",
                f"def test_{spec.name}_raises_{exc.lower()}() -> None:",
                f"    with pytest.raises({exc}):",
                f"        raise {exc}('placeholder')",
            ]
        )
    return "\n".join(lines) + "\n"


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.unit_gen")
    except ImportError:
        pytest.skip("aite.generation.unit_gen not importable in standalone environment")
    assert mod is not None


def test_synthesize_unit_file_is_valid_python() -> None:
    spec = FunctionSpec(name="parse_token", params=("raw: str",), returns="dict", raises=("ValueError",))
    source = _synthesize_unit_file("aite.auth", spec)
    tree = ast.parse(source)
    funcs = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    assert funcs == ["test_parse_token_happy_path", "test_parse_token_raises_valueerror"]


def test_synthesize_unit_file_handles_no_params_and_no_exceptions() -> None:
    spec = FunctionSpec(name="health_check", params=())
    source = _synthesize_unit_file("aite.api", spec)
    assert "Parameters: no args -> None" in source
    assert "pytest.raises" not in source
    ast.parse(source)


def test_synthesize_unit_file_generates_one_test_per_declared_exception() -> None:
    spec = FunctionSpec(name="load", params=("path",), raises=("FileNotFoundError", "ValueError", "KeyError"))
    tree = ast.parse(_synthesize_unit_file("aite.io", spec))
    funcs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    assert len(funcs) == 4
    assert all(name.startswith("test_load_") for name in funcs)


def test_synthesize_unit_file_preserves_module_docstring() -> None:
    spec = FunctionSpec(name="compute", params=("x", "y"))
    tree = ast.parse(_synthesize_unit_file("pkg.core", spec))
    doc = ast.get_docstring(tree)
    assert doc == "Generated tests for pkg.core.compute."
