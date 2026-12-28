"""Greedy t-way (pairwise default) combinatorial covering array generator."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

Constraint = Callable[[Mapping[str, Any]], bool]


@dataclass(frozen=True, slots=True)
class CombinatorialReport:
    """Covering array and coverage metrics for a combinatorial generation run."""

    strength: int
    cases: tuple[dict[str, Any], ...]
    total_tuples: int
    covered_tuples: int
    cartesian_size: int

    @property
    def coverage(self) -> float:
        if self.total_tuples == 0:
            return 1.0
        return self.covered_tuples / self.total_tuples

    @property
    def reduction_ratio(self) -> float:
        if self.cartesian_size == 0:
            return 0.0
        return 1.0 - (len(self.cases) / self.cartesian_size)


class PairwiseGenerator:
    """Constructs compact t-way covering arrays with optional constraints."""

    def __init__(self, *, strength: int = 2) -> None:
        if strength < 1:
            raise ValueError("strength must be >= 1")
        self.strength = strength

    def generate(
        self,
        factors: Mapping[str, Sequence[Any]],
        *,
        constraints: Sequence[Constraint] = (),
    ) -> CombinatorialReport:
        """Build a covering array over ``factors`` satisfying all ``constraints``."""
        names = list(factors.keys())
        if not names:
            return CombinatorialReport(self.strength, (), 0, 0, 0)
        for name, values in factors.items():
            if not values:
                raise ValueError(f"Factor '{name}' must have at least one value")

        effective_t = min(self.strength, len(names))
        cartesian_size = 1
        for name in names:
            cartesian_size *= len(factors[name])

        if effective_t == len(names):
            cases = [
                dict(zip(names, combo))
                for combo in itertools.product(*(factors[n] for n in names))
            ]
            cases = [c for c in cases if self._allowed(c, constraints)]
            total = len(cases)
            return CombinatorialReport(effective_t, tuple(cases), total, total, cartesian_size)

        uncovered = self._build_uncovered(names, factors, effective_t, constraints)
        total_tuples = len(uncovered)

        # Horizontal + vertical greedy IPO-style growth.
        rows: list[dict[str, Any]] = []
        prefix_names = names[:effective_t]
        for combo in itertools.product(*(factors[n] for n in prefix_names)):
            row = dict(zip(prefix_names, combo))
            if self._allowed_partial(row, constraints):
                rows.append(row)

        for col_idx in range(effective_t, len(names)):
            col_name = names[col_idx]
            col_values = list(factors[col_name])
            prev_names = names[:col_idx]
            pending = {
                tup
                for tup in uncovered
                if col_name in (p[0] for p in tup)
                and all(p[0] in prev_names or p[0] == col_name for p in tup)
            }

            for row in rows:
                best_val = col_values[0]
                best_gain = -1
                for val in col_values:
                    candidate = {**row, col_name: val}
                    if not self._allowed_partial(candidate, constraints):
                        continue
                    gain = self._count_new_coverage(candidate, pending)
                    if gain > best_gain:
                        best_gain = gain
                        best_val = val
                row[col_name] = best_val
                pending -= self._tuples_in_row(row, pending)

            # Vertical extension for remaining tuples involving col_name.
            while pending:
                seed_tuple = min(pending, key=lambda t: repr(t))
                new_row: dict[str, Any] = dict(seed_tuple)
                for n in names[: col_idx + 1]:
                    if n in new_row:
                        continue
                    best_val = factors[n][0]
                    best_gain = -1
                    for val in factors[n]:
                        candidate = {**new_row, n: val}
                        if not self._allowed_partial(candidate, constraints):
                            continue
                        gain = self._count_new_coverage(candidate, pending)
                        if gain > best_gain:
                            best_gain = gain
                            best_val = val
                    new_row[n] = best_val
                if not self._allowed_partial(new_row, constraints):
                    pending.discard(seed_tuple)
                    continue
                rows.append(new_row)
                covered_now = self._tuples_in_row(new_row, pending)
                if not covered_now:
                    pending.discard(seed_tuple)
                else:
                    pending -= covered_now

        valid_rows = [r for r in rows if self._allowed(r, constraints)]
        covered_set: set[tuple[tuple[str, Any], ...]] = set()
        for row in valid_rows:
            for combo_names in itertools.combinations(names, effective_t):
                tup = tuple((n, row[n]) for n in combo_names)
                if tup in uncovered:
                    covered_set.add(tup)

        return CombinatorialReport(
            strength=effective_t,
            cases=tuple(valid_rows),
            total_tuples=total_tuples,
            covered_tuples=len(covered_set),
            cartesian_size=cartesian_size,
        )

    def _build_uncovered(
        self,
        names: Sequence[str],
        factors: Mapping[str, Sequence[Any]],
        strength: int,
        constraints: Sequence[Constraint],
    ) -> set[tuple[tuple[str, Any], ...]]:
        tuples: set[tuple[tuple[str, Any], ...]] = set()
        for combo_names in itertools.combinations(names, strength):
            for combo_vals in itertools.product(*(factors[n] for n in combo_names)):
                partial = dict(zip(combo_names, combo_vals))
                if self._allowed_partial(partial, constraints):
                    tuples.add(tuple(zip(combo_names, combo_vals)))
        return tuples

    @staticmethod
    def _count_new_coverage(
        row: Mapping[str, Any],
        pending: set[tuple[tuple[str, Any], ...]],
    ) -> int:
        count = 0
        for tup in pending:
            if all(name in row and row[name] == val for name, val in tup):
                count += 1
        return count

    @staticmethod
    def _tuples_in_row(
        row: Mapping[str, Any],
        pending: set[tuple[tuple[str, Any], ...]],
    ) -> set[tuple[tuple[str, Any], ...]]:
        return {tup for tup in pending if all(name in row and row[name] == val for name, val in tup)}

    @staticmethod
    def _allowed(row: Mapping[str, Any], constraints: Sequence[Constraint]) -> bool:
        for fn in constraints:
            if not fn(row):
                return False
        return True

    @staticmethod
    def _allowed_partial(row: Mapping[str, Any], constraints: Sequence[Constraint]) -> bool:
        for fn in constraints:
            try:
                if not fn(row):
                    return False
            except KeyError:
                continue
        return True
