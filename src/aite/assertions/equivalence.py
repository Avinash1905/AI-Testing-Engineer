"""Equivalence partitioning test generator with weak/strong normal and robust modes."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import Enum
from typing import Any, Sequence


class CoverageCriterion(str, Enum):
    """Equivalence class coverage strategy."""

    WEAK_NORMAL = "weak_normal"
    STRONG_NORMAL = "strong_normal"
    WEAK_ROBUST = "weak_robust"
    STRONG_ROBUST = "strong_robust"


@dataclass(frozen=True, slots=True)
class EquivalenceClass:
    """Single equivalence partition represented by one canonical sample."""

    label: str
    representative: Any
    is_valid: bool = True
    description: str = ""


@dataclass(frozen=True, slots=True)
class ParameterPartitions:
    """All equivalence classes defined for a single input parameter."""

    parameter: str
    classes: tuple[EquivalenceClass, ...]

    @property
    def valid_classes(self) -> tuple[EquivalenceClass, ...]:
        return tuple(c for c in self.classes if c.is_valid)

    @property
    def invalid_classes(self) -> tuple[EquivalenceClass, ...]:
        return tuple(c for c in self.classes if not c.is_valid)

    def default_valid(self) -> EquivalenceClass:
        valid = self.valid_classes
        if not valid:
            raise ValueError(f"Parameter '{self.parameter}' has no valid equivalence class")
        return valid[0]


@dataclass(frozen=True, slots=True)
class PartitionTestCase:
    """Materialized test vector covering a combination of equivalence classes."""

    case_id: str
    inputs: dict[str, Any]
    covered_classes: dict[str, str]
    expected_valid: bool
    invalid_parameters: tuple[str, ...] = ()


class EquivalencePartitionGenerator:
    """Generates minimal test suites satisfying standard equivalence-class criteria."""

    def generate(
        self,
        parameters: Sequence[ParameterPartitions],
        criterion: CoverageCriterion = CoverageCriterion.WEAK_ROBUST,
    ) -> list[PartitionTestCase]:
        if not parameters:
            return []

        if criterion is CoverageCriterion.WEAK_NORMAL:
            return self._weak_normal(parameters)
        if criterion is CoverageCriterion.STRONG_NORMAL:
            return self._cartesian(parameters, include_invalid=False)
        if criterion is CoverageCriterion.WEAK_ROBUST:
            cases = self._weak_normal(parameters)
            cases.extend(self._single_fault_invalid(parameters, start_index=len(cases) + 1))
            return cases
        return self._cartesian(parameters, include_invalid=True)

    def compute_coverage(
        self,
        parameters: Sequence[ParameterPartitions],
        cases: Sequence[PartitionTestCase],
    ) -> float:
        """Return fraction of all declared equivalence classes exercised by ``cases``."""
        all_keys = {
            (param.parameter, eq.label)
            for param in parameters
            for eq in param.classes
        }
        if not all_keys:
            return 1.0
        hit = {
            (param_name, label)
            for case in cases
            for param_name, label in case.covered_classes.items()
        }
        return len(all_keys & hit) / len(all_keys)

    def _weak_normal(self, parameters: Sequence[ParameterPartitions]) -> list[PartitionTestCase]:
        valid_lists = [param.valid_classes for param in parameters]
        for param, vlist in zip(parameters, valid_lists):
            if not vlist:
                raise ValueError(f"Parameter '{param.parameter}' requires at least one valid class")
        max_len = max(len(vlist) for vlist in valid_lists)
        cases: list[PartitionTestCase] = []
        for idx in range(max_len):
            inputs: dict[str, Any] = {}
            covered: dict[str, str] = {}
            for param, vlist in zip(parameters, valid_lists):
                chosen = vlist[min(idx, len(vlist) - 1)]
                inputs[param.parameter] = chosen.representative
                covered[param.parameter] = chosen.label
            cases.append(
                PartitionTestCase(
                    case_id=f"eq_normal_{idx + 1}",
                    inputs=inputs,
                    covered_classes=covered,
                    expected_valid=True,
                )
            )
        return cases

    def _single_fault_invalid(
        self,
        parameters: Sequence[ParameterPartitions],
        *,
        start_index: int,
    ) -> list[PartitionTestCase]:
        baseline = {p.parameter: p.default_valid() for p in parameters}
        cases: list[PartitionTestCase] = []
        counter = start_index
        for param in parameters:
            for invalid in param.invalid_classes:
                inputs = {name: eq.representative for name, eq in baseline.items()}
                covered = {name: eq.label for name, eq in baseline.items()}
                inputs[param.parameter] = invalid.representative
                covered[param.parameter] = invalid.label
                cases.append(
                    PartitionTestCase(
                        case_id=f"eq_invalid_{counter}",
                        inputs=inputs,
                        covered_classes=covered,
                        expected_valid=False,
                        invalid_parameters=(param.parameter,),
                    )
                )
                counter += 1
        return cases

    def _cartesian(
        self,
        parameters: Sequence[ParameterPartitions],
        *,
        include_invalid: bool,
    ) -> list[PartitionTestCase]:
        pools = [param.classes if include_invalid else param.valid_classes for param in parameters]
        cases: list[PartitionTestCase] = []
        for idx, combo in enumerate(itertools.product(*pools), start=1):
            inputs: dict[str, Any] = {}
            covered: dict[str, str] = {}
            invalid_params: list[str] = []
            for param, eq in zip(parameters, combo):
                inputs[param.parameter] = eq.representative
                covered[param.parameter] = eq.label
                if not eq.is_valid:
                    invalid_params.append(param.parameter)
            cases.append(
                PartitionTestCase(
                    case_id=f"eq_combo_{idx}",
                    inputs=inputs,
                    covered_classes=covered,
                    expected_valid=not invalid_params,
                    invalid_parameters=tuple(invalid_params),
                )
            )
        return cases
