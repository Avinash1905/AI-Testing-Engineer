"""Quality, coverage, and mutation-testing metrics for generated suites."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
from typing import Dict, Iterable, Sequence


@dataclass(frozen=True)
class QualityMetrics:
    """Aggregated evaluation scorecard for a generated test suite."""

    syntax_validity: float
    assertion_density: float
    mutation_score: float
    coverage_pct: float
    flake_rate: float
    composite_score: float

    def to_dict(self) -> Dict[str, float]:
        return asdict(self)


def syntax_valid_rate(snippets: Sequence[str]) -> float:
    """Fraction of Python test snippets that parse without `SyntaxError`."""
    if not snippets:
        return 0.0
    valid = 0
    for code in snippets:
        try:
            ast.parse(code)
            valid += 1
        except SyntaxError:
            continue
    return round(valid / len(snippets), 4)


def assertion_density(snippets: Sequence[str]) -> float:
    """Average number of assertion statements per test function."""
    test_count = 0
    assert_count = 0
    for code in snippets:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                test_count += 1
                for child in ast.walk(node):
                    if isinstance(child, ast.Assert):
                        assert_count += 1
                    elif isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
                        if child.func.attr.startswith("assert") or child.func.attr == "raises":
                            assert_count += 1
    if test_count == 0:
        return 0.0
    return round(assert_count / test_count, 4)


def mutation_score(killed: int, survived: int, timeout: int = 0) -> float:
    """Compute mutation score in [0.0, 1.0]."""
    if killed < 0 or survived < 0 or timeout < 0:
        raise ValueError("Mutation counts must be non-negative")
    total = killed + survived + timeout
    if total == 0:
        return 0.0
    return round((killed + timeout) / total, 4)


def flake_rate(outcomes: Iterable[bool]) -> float:
    """Fraction of runs whose outcome flipped relative to the prior run."""
    seq = list(outcomes)
    if len(seq) < 2:
        return 0.0
    flips = sum(1 for prev, curr in zip(seq, seq[1:]) if prev != curr)
    return round(flips / (len(seq) - 1), 4)


def composite_quality_score(
    *,
    syntax_validity: float,
    assertions_per_test: float,
    mutation: float,
    coverage_pct: float,
    flake: float,
) -> float:
    """Weighted quality index scaled to [0, 100]."""
    norm_assert = min(1.0, assertions_per_test / 2.5)
    norm_cov = max(0.0, min(1.0, coverage_pct / 100.0))
    stability = max(0.0, min(1.0, 1.0 - flake))
    score = (
        0.25 * max(0.0, min(1.0, syntax_validity))
        + 0.15 * norm_assert
        + 0.30 * max(0.0, min(1.0, mutation))
        + 0.20 * norm_cov
        + 0.10 * stability
    )
    return round(score * 100.0, 2)


def evaluate_generated_code(
    snippets: Sequence[str],
    *,
    killed_mutants: int = 0,
    survived_mutants: int = 0,
    coverage_pct: float = 0.0,
    outcomes: Sequence[bool] = (),
) -> QualityMetrics:
    """Evaluate a collection of generated Python test snippets."""
    s_valid = syntax_valid_rate(snippets)
    a_density = assertion_density(snippets)
    m_score = mutation_score(killed_mutants, survived_mutants)
    f_rate = flake_rate(outcomes)
    composite = composite_quality_score(
        syntax_validity=s_valid,
        assertions_per_test=a_density,
        mutation=m_score,
        coverage_pct=coverage_pct,
        flake=f_rate,
    )
    return QualityMetrics(
        syntax_validity=s_valid,
        assertion_density=a_density,
        mutation_score=m_score,
        coverage_pct=round(coverage_pct, 2),
        flake_rate=f_rate,
        composite_score=composite,
    )
