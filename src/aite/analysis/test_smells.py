"""Python AST-based test smell detector."""

from __future__ import annotations

import ast
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SmellFinding:
    """Single detected smell inside a Python test module."""

    rule_id: str
    severity: str
    test_name: str
    lineno: int
    message: str
    suggestion: str
    filename: str = "<memory>"


@dataclass(frozen=True, slots=True)
class TestSmellReport:
    """Aggregated findings for an analyzed test source string."""

    filename: str
    test_count: int
    findings: tuple[SmellFinding, ...]

    @property
    def by_severity(self) -> dict[str, int]:
        counts: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
        for finding in self.findings:
            counts[finding.severity] = counts.get(finding.severity, 0) + 1
        return counts


class TestSmellDetector:
    """Scans Python test ASTs for maintainability and flakiness anti-patterns."""

    def __init__(
        self,
        max_test_lines: int = 45,
        max_assertions: int = 10,
        max_magic_numbers: int = 4,
    ) -> None:
        self.max_test_lines = max_test_lines
        self.max_assertions = max_assertions
        self.max_magic_numbers = max_magic_numbers

    def scan(self, source: str, filename: str = "<memory>") -> TestSmellReport:
        """Parse and analyze Python test source code for smells."""
        tree = ast.parse(source, filename=filename)
        findings: list[SmellFinding] = []
        test_count = 0

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_"):
                    test_count += 1
                    findings.extend(self._inspect_test(node, filename))

        findings.sort(key=lambda f: (f.lineno, f.rule_id, f.test_name))
        return TestSmellReport(
            filename=filename,
            test_count=test_count,
            findings=tuple(findings),
        )

    def _inspect_test(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        filename: str,
    ) -> list[SmellFinding]:
        found: list[SmellFinding] = []
        name = node.name

        if self._has_skip_decorator(node):
            found.append(
                SmellFinding(
                    rule_id="TS001",
                    severity="low",
                    test_name=name,
                    lineno=node.lineno,
                    message="Test is unconditionally or conditionally marked skipped.",
                    suggestion="Ensure a tracking issue exists or re-enable the test.",
                    filename=filename,
                )
            )

        assertion_count = self._count_assertions(node)
        if assertion_count == 0 and not self._expects_exception(node):
            found.append(
                SmellFinding(
                    rule_id="TS002",
                    severity="high",
                    test_name=name,
                    lineno=node.lineno,
                    message="Test contains no assertion or raises expectation.",
                    suggestion="Add explicit assertions validating expected behavior.",
                    filename=filename,
                )
            )
        elif assertion_count > self.max_assertions:
            found.append(
                SmellFinding(
                    rule_id="TS003",
                    severity="medium",
                    test_name=name,
                    lineno=node.lineno,
                    message=f"Test contains {assertion_count} assertions (limit {self.max_assertions}).",
                    suggestion="Split into smaller focused tests verifying one behavior each.",
                    filename=filename,
                )
            )

        span = (node.end_lineno or node.lineno) - node.lineno + 1
        if span > self.max_test_lines:
            found.append(
                SmellFinding(
                    rule_id="TS004",
                    severity="medium",
                    test_name=name,
                    lineno=node.lineno,
                    message=f"Test spans {span} lines (limit {self.max_test_lines}).",
                    suggestion="Extract repeated setup into fixtures or helper functions.",
                    filename=filename,
                )
            )

        for inner in ast.walk(node):
            if isinstance(inner, ast.Call):
                callee = _dotted_name(inner.func)
                if callee in {"time.sleep", "sleep", "asyncio.sleep"}:
                    found.append(
                        SmellFinding(
                            rule_id="TS005",
                            severity="high",
                            test_name=name,
                            lineno=inner.lineno,
                            message=f"Hard-coded sleep call `{callee}()` introduces flakiness.",
                            suggestion="Use explicit polling conditions, events, or fake clocks.",
                            filename=filename,
                        )
                    )
                elif callee == "print":
                    found.append(
                        SmellFinding(
                            rule_id="TS006",
                            severity="low",
                            test_name=name,
                            lineno=inner.lineno,
                            message="Debug print() statement left in test body.",
                            suggestion="Remove print() or assert on captured output instead.",
                            filename=filename,
                        )
                    )
            elif isinstance(inner, ast.ExceptHandler):
                if inner.type is None or (
                    isinstance(inner.type, ast.Name) and inner.type.id in {"Exception", "BaseException"}
                ):
                    found.append(
                        SmellFinding(
                            rule_id="TS007",
                            severity="high",
                            test_name=name,
                            lineno=inner.lineno,
                            message="Overly broad exception handler may swallow real failures.",
                            suggestion="Catch the exact exception type or use pytest.raises().",
                            filename=filename,
                        )
                    )
            elif isinstance(inner, ast.Assert):
                if isinstance(inner.test, ast.Constant) and inner.test.value is True:
                    found.append(
                        SmellFinding(
                            rule_id="TS008",
                            severity="high",
                            test_name=name,
                            lineno=inner.lineno,
                            message="Tautological `assert True` never verifies behavior.",
                            suggestion="Replace with a meaningful post-condition check.",
                            filename=filename,
                        )
                    )

        magic_count = self._count_magic_numbers(node)
        if magic_count > self.max_magic_numbers:
            found.append(
                SmellFinding(
                    rule_id="TS009",
                    severity="low",
                    test_name=name,
                    lineno=node.lineno,
                    message=f"Test contains {magic_count} magic numeric literals.",
                    suggestion="Bind important constants to descriptive local variables.",
                    filename=filename,
                )
            )

        return found

    @staticmethod
    def _has_skip_decorator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        for dec in node.decorator_list:
            name = _dotted_name(dec.func if isinstance(dec, ast.Call) else dec)
            if name and ("skip" in name.lower() or "xfail" in name.lower()):
                return True
        return False

    @staticmethod
    def _count_assertions(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
        count = 0
        for inner in ast.walk(node):
            if isinstance(inner, ast.Assert):
                count += 1
            elif isinstance(inner, ast.Call):
                callee = _dotted_name(inner.func)
                if callee and callee.split(".")[-1].startswith("assert"):
                    count += 1
        return count

    @staticmethod
    def _expects_exception(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call):
                callee = _dotted_name(inner.func)
                if callee and any(
                    token in callee for token in ("raises", "assertRaises", "assert_raises")
                ):
                    return True
        return False

    @staticmethod
    def _count_magic_numbers(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
        count = 0
        for inner in ast.walk(node):
            if isinstance(inner, ast.Constant) and isinstance(inner.value, (int, float)):
                if isinstance(inner.value, bool):
                    continue
                if inner.value not in (0, 1, -1, 2):
                    count += 1
        return count


def _dotted_name(expr: ast.AST) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        prefix = _dotted_name(expr.value)
        return f"{prefix}.{expr.attr}" if prefix else expr.attr
    return ""
