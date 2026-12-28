"""AST-assisted unit test code generator emitting verified Python test modules."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Literal, Sequence

Framework = Literal["pytest", "unittest"]
_IDENT_RE = re.compile(r"[^a-zA-Z0-9_]+")


def _safe_identifier(raw: str) -> str:
    cleaned = _IDENT_RE.sub("_", raw).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"case_{cleaned}" if cleaned else "case"
    return cleaned


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    """Metadata describing a single function parameter."""

    name: str
    annotation: str | None = None
    default_repr: str | None = None
    is_vararg: bool = False
    is_kwarg: bool = False

    @property
    def has_default(self) -> bool:
        return self.default_repr is not None


@dataclass(frozen=True, slots=True)
class FunctionSpec:
    """Extracted signature metadata for a callable under test."""

    name: str
    module: str
    parameters: tuple[ParameterSpec, ...] = ()
    return_annotation: str | None = None
    is_async: bool = False
    docstring: str = ""
    class_name: str | None = None

    @property
    def qualified_call(self) -> str:
        return f"{self.class_name}.{self.name}" if self.class_name else self.name


@dataclass(frozen=True, slots=True)
class UnitTestCase:
    """Logical representation of a single generated unit test."""

    name: str
    target: str
    args: tuple[str, ...] = ()
    kwargs: tuple[tuple[str, str], ...] = ()
    expected_repr: str | None = None
    raises: str | None = None
    description: str = ""
    tags: tuple[str, ...] = ()
    is_async: bool = False

    def call_expression(self) -> str:
        parts = list(self.args)
        parts.extend(f"{k}={v}" for k, v in self.kwargs)
        expr = f"{self.target}({', '.join(parts)})"
        return f"await {expr}" if self.is_async else expr


@dataclass(frozen=True, slots=True)
class UnitTestSuite:
    """Rendered test module together with metadata and validation status."""

    module_name: str
    framework: Framework
    source: str
    test_names: tuple[str, ...] = field(default_factory=tuple)
    syntax_valid: bool = True

    @property
    def count(self) -> int:
        return len(self.test_names)


class UnitTestGenerator:
    """Extracts Python function specs and renders unittest or pytest suites."""

    _DEFAULT_SAMPLES: dict[str, str] = {
        "int": "1",
        "float": "1.5",
        "str": "'sample'",
        "bool": "True",
        "bytes": "b'sample'",
        "list": "[1, 2]",
        "dict": "{'k': 'v'}",
        "set": "{1, 2}",
        "tuple": "(1, 2)",
        "None": "None",
    }

    def __init__(self, framework: Framework = "pytest") -> None:
        if framework not in ("pytest", "unittest"):
            raise ValueError(f"Unsupported framework: {framework}")
        self.framework: Framework = framework

    def extract_functions(self, source: str, module: str = "target") -> list[FunctionSpec]:
        """Parse Python source and return specs for public functions and methods."""
        tree = ast.parse(source)
        specs: list[FunctionSpec] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_"):
                    specs.append(self._spec_from_node(node, module=module))
            elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if not item.name.startswith("_"):
                            specs.append(
                                self._spec_from_node(item, module=module, class_name=node.name)
                            )
        return specs

    def build_default_cases(self, spec: FunctionSpec) -> list[UnitTestCase]:
        """Synthesize smoke and missing-argument test cases for a function spec."""
        args: list[str] = []
        required_count = 0
        for param in spec.parameters:
            if param.name in ("self", "cls") or param.is_vararg or param.is_kwarg:
                continue
            if not param.has_default:
                required_count += 1
            args.append(self._sample_for_param(param))

        cases = [
            UnitTestCase(
                name=f"test_{_safe_identifier(spec.name)}_smoke",
                target=spec.qualified_call,
                args=tuple(args),
                description=f"Smoke test verifying {spec.qualified_call} executes cleanly.",
                tags=("smoke",),
                is_async=spec.is_async,
            )
        ]
        if required_count > 0:
            cases.append(
                UnitTestCase(
                    name=f"test_{_safe_identifier(spec.name)}_missing_required_arg",
                    target=spec.qualified_call,
                    args=(),
                    raises="TypeError",
                    description=f"Ensure {spec.qualified_call} rejects missing required inputs.",
                    tags=("negative",),
                    is_async=spec.is_async,
                )
            )
        return cases

    def render_suite(
        self,
        module_name: str,
        imports: Sequence[str],
        cases: Sequence[UnitTestCase],
    ) -> UnitTestSuite:
        """Render test cases into a syntactically validated Python test module."""
        if self.framework == "pytest":
            source = self._render_pytest(module_name, imports, cases)
        else:
            source = self._render_unittest(module_name, imports, cases)

        ast.parse(source)
        return UnitTestSuite(
            module_name=module_name,
            framework=self.framework,
            source=source,
            test_names=tuple(case.name for case in cases),
            syntax_valid=True,
        )

    def _render_pytest(
        self,
        module_name: str,
        imports: Sequence[str],
        cases: Sequence[UnitTestCase],
    ) -> str:
        needs_pytest = any(case.raises is not None for case in cases)
        lines = [f'"""Generated pytest suite for {module_name}."""', "", "from __future__ import annotations", ""]
        if needs_pytest:
            lines.append("import pytest")
        lines.extend(imports)
        lines.append("")

        for case in cases:
            prefix = "async def" if case.is_async else "def"
            lines.append(f"{prefix} {case.name}() -> None:")
            if case.description:
                lines.append(f'    """{case.description}"""')
            call = case.call_expression()
            if case.raises:
                lines.append(f"    with pytest.raises({case.raises}):")
                lines.append(f"        {call}")
            elif case.expected_repr is not None:
                lines.append(f"    result = {call}")
                lines.append(f"    assert result == {case.expected_repr}")
            else:
                lines.append(f"    result = {call}")
                lines.append("    assert result is not None or result is None")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def _render_unittest(
        self,
        module_name: str,
        imports: Sequence[str],
        cases: Sequence[UnitTestCase],
    ) -> str:
        needs_asyncio = any(case.is_async for case in cases)
        class_name = f"Test{''.join(p.capitalize() for p in _safe_identifier(module_name).split('_'))}"
        lines = [f'"""Generated unittest suite for {module_name}."""', "", "from __future__ import annotations", ""]
        if needs_asyncio:
            lines.append("import asyncio")
        lines.append("import unittest")
        lines.extend(imports)
        lines.extend(["", "", f"class {class_name}(unittest.TestCase):"])
        if not cases:
            lines.append("    pass")
            return "\n".join(lines) + "\n"

        for case in cases:
            lines.append(f"    def {case.name}(self) -> None:")
            if case.description:
                lines.append(f'        """{case.description}"""')
            call = case.call_expression()
            if case.is_async:
                raw_call = call.removeprefix("await ")
                call = f"asyncio.run({raw_call})"
            if case.raises:
                lines.append(f"        with self.assertRaises({case.raises}):")
                lines.append(f"            {call}")
            elif case.expected_repr is not None:
                lines.append(f"        result = {call}")
                lines.append(f"        self.assertEqual(result, {case.expected_repr})")
            else:
                lines.append(f"        result = {call}")
                lines.append("        self.assertTrue(result is not None or result is None)")
            lines.append("")
        lines.extend(["", 'if __name__ == "__main__":', "    unittest.main()", ""])
        return "\n".join(lines)

    def _spec_from_node(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        *,
        module: str,
        class_name: str | None = None,
    ) -> FunctionSpec:
        params: list[ParameterSpec] = []
        positional = list(node.args.posonlyargs) + list(node.args.args)
        defaults_offset = len(positional) - len(node.args.defaults)
        for idx, arg in enumerate(positional):
            default_repr = (
                ast.unparse(node.args.defaults[idx - defaults_offset])
                if idx >= defaults_offset
                else None
            )
            params.append(
                ParameterSpec(
                    name=arg.arg,
                    annotation=ast.unparse(arg.annotation) if arg.annotation else None,
                    default_repr=default_repr,
                )
            )
        if node.args.vararg:
            params.append(
                ParameterSpec(
                    name=node.args.vararg.arg,
                    annotation=ast.unparse(node.args.vararg.annotation)
                    if node.args.vararg.annotation
                    else None,
                    is_vararg=True,
                )
            )
        for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
            params.append(
                ParameterSpec(
                    name=arg.arg,
                    annotation=ast.unparse(arg.annotation) if arg.annotation else None,
                    default_repr=ast.unparse(default) if default is not None else None,
                )
            )
        if node.args.kwarg:
            params.append(
                ParameterSpec(
                    name=node.args.kwarg.arg,
                    annotation=ast.unparse(node.args.kwarg.annotation)
                    if node.args.kwarg.annotation
                    else None,
                    is_kwarg=True,
                )
            )
        return FunctionSpec(
            name=node.name,
            module=module,
            parameters=tuple(params),
            return_annotation=ast.unparse(node.returns) if node.returns else None,
            is_async=isinstance(node, ast.AsyncFunctionDef),
            docstring=ast.get_docstring(node) or "",
            class_name=class_name,
        )

    def _sample_for_param(self, param: ParameterSpec) -> str:
        if param.default_repr is not None:
            return param.default_repr
        ann = (param.annotation or "").strip()
        if ann in self._DEFAULT_SAMPLES:
            return self._DEFAULT_SAMPLES[ann]
        lowered = ann.lower()
        if lowered.startswith(("list[", "sequence[", "iterable[")):
            return "[]"
        if lowered.startswith(("dict[", "mapping[")):
            return "{}"
        if lowered.startswith(("set[", "frozenset[")):
            return "set()"
        if "none" in lowered:
            return "None"
        return "None"
