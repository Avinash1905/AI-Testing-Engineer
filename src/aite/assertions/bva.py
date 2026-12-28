"""Boundary-value analysis (BVA) test point and vector generator."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import Enum
from typing import Any, Sequence


class BVAMode(str, Enum):
    """BVA strength controlling which off-boundary points are synthesized."""

    STANDARD = "standard"  # min, min+, nom, max-, max
    ROBUST = "robust"  # adds min-, max+
    WORST_CASE = "worst_case"  # Cartesian product over standard points
    ROBUST_WORST_CASE = "robust_worst_case"  # Cartesian product over robust points


@dataclass(frozen=True, slots=True)
class BoundaryPoint:
    """Single generated boundary probe for a named domain."""

    domain: str
    value: Any
    position: str
    is_valid: bool


@dataclass(frozen=True, slots=True)
class NumericDomain:
    """Closed or open numeric interval ``[low, high]`` with configurable step."""

    name: str
    low: int | float
    high: int | float
    step: int | float = 1
    inclusive_low: bool = True
    inclusive_high: bool = True

    def __post_init__(self) -> None:
        if self.low >= self.high:
            raise ValueError(f"Domain '{self.name}' requires low < high")
        if self.step <= 0:
            raise ValueError(f"Domain '{self.name}' requires positive step")

    @property
    def nominal(self) -> int | float:
        mid = (self.low + self.high) / 2
        if isinstance(self.low, int) and isinstance(self.high, int) and isinstance(self.step, int):
            return int(mid)
        return mid

    def is_valid(self, value: int | float) -> bool:
        low_ok = value >= self.low if self.inclusive_low else value > self.low
        high_ok = value <= self.high if self.inclusive_high else value < self.high
        return low_ok and high_ok


@dataclass(frozen=True, slots=True)
class LengthDomain:
    """Valid length range for strings or sequences."""

    name: str
    min_length: int
    max_length: int
    fill_char: str = "a"

    def __post_init__(self) -> None:
        if self.min_length < 0 or self.max_length < self.min_length:
            raise ValueError(f"Invalid length bounds for domain '{self.name}'")

    @property
    def nominal(self) -> int:
        return (self.min_length + self.max_length) // 2

    def materialize(self, length: int) -> str:
        if length <= 0:
            return ""
        return self.fill_char * length


@dataclass(frozen=True, slots=True)
class BoundaryVector:
    """Multi-parameter BVA test case with aggregate validity flag."""

    label: str
    values: dict[str, Any]
    expected_valid: bool


class BoundaryValueGenerator:
    """Synthesizes single-fault and worst-case boundary-value test suites."""

    def points_for_numeric(
        self,
        domain: NumericDomain,
        *,
        include_robust: bool = False,
    ) -> list[BoundaryPoint]:
        step = domain.step
        raw = [
            (domain.low, "min"),
            (domain.low + step, "min_plus"),
            (domain.nominal, "nominal"),
            (domain.high - step, "max_minus"),
            (domain.high, "max"),
        ]
        if include_robust:
            raw.insert(0, (domain.low - step, "min_minus"))
            raw.append((domain.high + step, "max_plus"))

        seen: set[int | float] = set()
        points: list[BoundaryPoint] = []
        for value, pos in raw:
            if value in seen:
                continue
            seen.add(value)
            points.append(
                BoundaryPoint(
                    domain=domain.name,
                    value=value,
                    position=pos,
                    is_valid=domain.is_valid(value),
                )
            )
        return points

    def points_for_length(
        self,
        domain: LengthDomain,
        *,
        include_robust: bool = False,
    ) -> list[BoundaryPoint]:
        candidates = [
            (domain.min_length, "min_len"),
            (domain.min_length + 1, "min_len_plus"),
            (domain.nominal, "nominal_len"),
            (domain.max_length - 1, "max_len_minus"),
            (domain.max_length, "max_len"),
        ]
        if include_robust:
            if domain.min_length > 0:
                candidates.insert(0, (domain.min_length - 1, "min_len_minus"))
            candidates.append((domain.max_length + 1, "max_len_plus"))

        seen: set[int] = set()
        points: list[BoundaryPoint] = []
        for length, pos in candidates:
            if length < 0 or length in seen:
                continue
            seen.add(length)
            is_valid = domain.min_length <= length <= domain.max_length
            points.append(
                BoundaryPoint(
                    domain=domain.name,
                    value=domain.materialize(length),
                    position=pos,
                    is_valid=is_valid,
                )
            )
        return points

    def generate_vectors(
        self,
        domains: Sequence[NumericDomain | LengthDomain],
        mode: BVAMode = BVAMode.ROBUST,
    ) -> list[BoundaryVector]:
        """Generate test vectors across multiple domains using ``mode``."""
        if not domains:
            return []
        include_robust = mode in (BVAMode.ROBUST, BVAMode.ROBUST_WORST_CASE)
        per_domain: list[list[BoundaryPoint]] = []
        nominals: dict[str, Any] = {}
        for domain in domains:
            if isinstance(domain, NumericDomain):
                per_domain.append(self.points_for_numeric(domain, include_robust=include_robust))
                nominals[domain.name] = domain.nominal
            else:
                per_domain.append(self.points_for_length(domain, include_robust=include_robust))
                nominals[domain.name] = domain.materialize(domain.nominal)

        if mode in (BVAMode.WORST_CASE, BVAMode.ROBUST_WORST_CASE):
            vectors: list[BoundaryVector] = []
            for combo in itertools.product(*per_domain):
                values = {pt.domain: pt.value for pt in combo}
                label = "_".join(f"{pt.domain}={pt.position}" for pt in combo)
                vectors.append(
                    BoundaryVector(
                        label=label,
                        values=values,
                        expected_valid=all(pt.is_valid for pt in combo),
                    )
                )
            return vectors

        vectors = [BoundaryVector(label="all_nominal", values=dict(nominals), expected_valid=True)]
        for pts in per_domain:
            for pt in pts:
                if pt.position in ("nominal", "nominal_len"):
                    continue
                payload = dict(nominals)
                payload[pt.domain] = pt.value
                vectors.append(
                    BoundaryVector(
                        label=f"{pt.domain}={pt.position}",
                        values=payload,
                        expected_valid=pt.is_valid,
                    )
                )
        return vectors
