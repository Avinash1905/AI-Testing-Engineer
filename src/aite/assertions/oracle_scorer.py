"""Static AST-based assertion strength and test-oracle quality scorer."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class AssertionFinding:
    """Issue or quality signal identified inside a test function."""

    test_name: str
    line: int
    code: str
    message: str
    penalty: float


@dataclass(frozen=True, slots=True)
class TestOracleScore:
    """Oracle quality evaluation for a single test function."""

    test_name: str
    assertion_count: int
    strong_assertions: int
    weak_assertions: int
    score: float
    grade: str
    findings: tuple[AssertionFinding, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class SuiteOracleReport:
    """Aggregate assertion-strength report across an entire test module."""

    tests: tuple[TestOracleScore, ...]
    average_score: float
    total_assertions: int
    assertion_free_tests: tuple[str, ...]
    grade: str


_UNITTEST_STRONG = frozenset(
    {
        "assertEqual",
        "assertAlmostEqual",
        "assertDictEqual",
        "assertListEqual",
        "assertSetEqual",
        "assertSequenceEqual",
        "assertRaises",
        "assertRaisesRegex",
        "assertRegex",
        "assertIn",
        "assertNotIn",
        "assertGreater",
        "assertLess",
    }
)
_UNITTEST_WEAK = frozenset({"assertTrue", "assertFalse", "assertIsNotNone"})


class OracleScorer:
    """Scores Python test functions on oracle specificity, density, and tautologies."""

    def score_source(self, source: str) -> SuiteOracleReport:
        """Analyze every ``test_*`` function in ``source``."""
        tree = ast.parse(source)
        scores: list[TestOracleScore] = []

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                scores.append(self._score_function(node))

        if not scores:
            return SuiteOracleReport((), 0.0, 0, (), "F")

        avg = round(sum(s.score for s in scores) / len(scores), 4)
        total_asserts = sum(s.assertion_count for s in scores)
        assertion_free = tuple(s.test_name for s in scores if s.assertion_count == 0)
        return SuiteOracleReport(
            tests=tuple(scores),
            average_score=avg,
            total_assertions=total_asserts,
            assertion_free_tests=assertion_free,
            grade=self._grade(avg),
        )

    def _score_function(self, func: ast.FunctionDef | ast.AsyncFunctionDef) -> TestOracleScore:
        findings: list[AssertionFinding] = []
        strong = 0
        weak = 0

        for node in ast.walk(func):
            if isinstance(node, ast.Assert):
                cls, finding = self._classify_assert(func.name, node)
                if cls == "strong":
                    strong += 1
                else:
                    weak += 1
                if finding is not None:
                    findings.append(finding)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                if attr in _UNITTEST_STRONG:
                    strong += 1
                elif attr in _UNITTEST_WEAK:
                    weak += 1
                    findings.append(
                        AssertionFinding(
                            func.name,
                            node.lineno,
                            "weak_unittest_assert",
                            f"{attr} is coarse; prefer exact equality or domain-specific assertions.",
                            0.12,
                        )
                    )
                elif attr == "raises" and self._is_broad_exception_arg(node):
                    weak += 1
                    findings.append(
                        AssertionFinding(
                            func.name,
                            node.lineno,
                            "broad_raises",
                            "pytest.raises catches overly broad Exception/BaseException.",
                            0.25,
                        )
                    )
                elif attr == "raises":
                    strong += 1
            elif isinstance(node, ast.ExceptHandler) and node.type is None:
                findings.append(
                    AssertionFinding(
                        func.name,
                        node.lineno,
                        "bare_except",
                        "Bare except inside test can silently mask failures.",
                        0.30,
                    )
                )

        total = strong + weak
        if total == 0:
            score = 0.0
            findings.append(
                AssertionFinding(
                    func.name,
                    func.lineno,
                    "missing_assertion",
                    "Test contains no assertions or exception checks.",
                    1.0,
                )
            )
        else:
            specificity = strong / total
            density_bonus = min(0.15, (total - 1) * 0.05)
            penalties = sum(f.penalty for f in findings)
            score = max(0.0, min(1.0, 0.55 + 0.45 * specificity + density_bonus - penalties))

        score = round(score, 4)
        return TestOracleScore(
            test_name=func.name,
            assertion_count=total,
            strong_assertions=strong,
            weak_assertions=weak,
            score=score,
            grade=self._grade(score),
            findings=tuple(findings),
        )

    def _classify_assert(
        self, test_name: str, node: ast.Assert
    ) -> tuple[str, AssertionFinding | None]:
        expr = node.test
        if isinstance(expr, ast.Constant):
            if expr.value is True:
                return (
                    "weak",
                    AssertionFinding(
                        test_name, node.lineno, "tautology", "Tautological 'assert True' verifies nothing.", 0.50
                    ),
                )
            return ("weak", None)
        if isinstance(expr, ast.Compare):
            if len(expr.ops) == 1 and isinstance(expr.ops[0], (ast.Is, ast.IsNot)):
                comp = expr.comparators[0]
                if isinstance(comp, ast.Constant) and comp.value is None:
                    return (
                        "weak",
                        AssertionFinding(
                            test_name,
                            node.lineno,
                            "none_only_check",
                            "Checking only 'is not None' leaves value semantics unverified.",
                            0.18,
                        ),
                    )
            if len(expr.ops) == 1 and ast.dump(expr.left) == ast.dump(expr.comparators[0]):
                return (
                    "weak",
                    AssertionFinding(
                        test_name,
                        node.lineno,
                        "self_comparison",
                        "Self-comparison assertion is tautological.",
                        0.45,
                    ),
                )
            return ("strong", None)
        if isinstance(expr, ast.Call):
            if isinstance(expr.func, ast.Name) and expr.func.id == "isinstance":
                return (
                    "weak",
                    AssertionFinding(
                        test_name,
                        node.lineno,
                        "type_only_check",
                        "Type-only assertion does not verify returned values.",
                        0.12,
                    ),
                )
            return ("strong", None)
        if isinstance(expr, ast.BoolOp):
            return ("strong", None)
        return ("weak", None)

    @staticmethod
    def _is_broad_exception_arg(call: ast.Call) -> bool:
        if not call.args:
            return False
        arg = call.args[0]
        return isinstance(arg, ast.Name) and arg.id in ("Exception", "BaseException")

    @staticmethod
    def _grade(score: float) -> str:
        if score >= 0.90:
            return "A"
        if score >= 0.80:
            return "B"
        if score >= 0.65:
            return "C"
        if score >= 0.50:
            return "D"
        return "F"
