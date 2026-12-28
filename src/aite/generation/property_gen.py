"""Pure-stdlib property-based testing strategies, runner, and shrinker."""

from __future__ import annotations

import random
import string
from abc import ABC, abstractmethod
from dataclasses import dataclass
from types import NoneType, UnionType
from typing import Any, Callable, Generic, Sequence, TypeVar, Union, get_args, get_origin

T = TypeVar("T")
U = TypeVar("U")


class Strategy(ABC, Generic[T]):
    """Base strategy capable of generating and shrinking typed values."""

    @abstractmethod
    def draw(self, rng: random.Random) -> T:
        """Draw a single sample using ``rng``."""

    def shrink(self, value: T) -> list[T]:
        """Yield simpler candidate values close to ``value``."""
        return []

    def map(self, fn: Callable[[T], U]) -> Strategy[U]:
        """Transform drawn values with ``fn``."""
        return _MappedStrategy(self, fn)

    def filter(self, predicate: Callable[[T], bool], *, max_tries: int = 100) -> Strategy[T]:
        """Constrain drawn values to satisfy ``predicate``."""
        return _FilteredStrategy(self, predicate, max_tries=max_tries)


class _MappedStrategy(Strategy[U], Generic[T, U]):
    def __init__(self, base: Strategy[T], fn: Callable[[T], U]) -> None:
        self._base = base
        self._fn = fn

    def draw(self, rng: random.Random) -> U:
        return self._fn(self._base.draw(rng))


class _FilteredStrategy(Strategy[T]):
    def __init__(self, base: Strategy[T], predicate: Callable[[T], bool], *, max_tries: int) -> None:
        self._base = base
        self._predicate = predicate
        self._max_tries = max_tries

    def draw(self, rng: random.Random) -> T:
        for _ in range(self._max_tries):
            candidate = self._base.draw(rng)
            if self._predicate(candidate):
                return candidate
        raise RuntimeError(f"Failed to satisfy filter predicate within {self._max_tries} tries")

    def shrink(self, value: T) -> list[T]:
        return [cand for cand in self._base.shrink(value) if self._predicate(cand)]


@dataclass(frozen=True, slots=True)
class IntStrategy(Strategy[int]):
    """Generates integers in ``[min_value, max_value]``."""

    min_value: int = -1000
    max_value: int = 1000

    def draw(self, rng: random.Random) -> int:
        return rng.randint(self.min_value, self.max_value)

    def shrink(self, value: int) -> list[int]:
        if value == 0 or (self.min_value > 0 and value == self.min_value):
            return []
        target = 0 if self.min_value <= 0 <= self.max_value else self.min_value
        candidates: list[int] = [target]
        step = value - target
        while abs(step) > 1:
            step //= 2
            mid = value - step
            if self.min_value <= mid <= self.max_value and mid != value:
                candidates.append(mid)
        return list(dict.fromkeys(candidates))


@dataclass(frozen=True, slots=True)
class FloatStrategy(Strategy[float]):
    """Generates finite floating-point numbers in ``[min_value, max_value]``."""

    min_value: float = -1000.0
    max_value: float = 1000.0

    def draw(self, rng: random.Random) -> float:
        return rng.uniform(self.min_value, self.max_value)

    def shrink(self, value: float) -> list[float]:
        target = 0.0 if self.min_value <= 0.0 <= self.max_value else self.min_value
        if abs(value - target) < 1e-6:
            return []
        rounded = round(value, 2)
        cands = [target, (value + target) / 2.0]
        if self.min_value <= rounded <= self.max_value and rounded != value:
            cands.append(rounded)
        return cands


@dataclass(frozen=True, slots=True)
class BoolStrategy(Strategy[bool]):
    """Generates boolean values with shrinking toward ``False``."""

    def draw(self, rng: random.Random) -> bool:
        return rng.choice((False, True))

    def shrink(self, value: bool) -> list[bool]:
        return [False] if value else []


@dataclass(frozen=True, slots=True)
class StringStrategy(Strategy[str]):
    """Generates strings from an alphabet within length bounds."""

    min_length: int = 0
    max_length: int = 32
    alphabet: str = string.ascii_letters + string.digits + " _-"

    def draw(self, rng: random.Random) -> str:
        length = rng.randint(self.min_length, self.max_length)
        return "".join(rng.choice(self.alphabet) for _ in range(length))

    def shrink(self, value: str) -> list[str]:
        if len(value) <= self.min_length:
            return []
        candidates: list[str] = []
        if self.min_length == 0:
            candidates.append("")
        half = max(self.min_length, len(value) // 2)
        candidates.append(value[:half])
        candidates.append(value[len(value) - half :])
        if len(value) - 1 >= self.min_length:
            candidates.append(value[:-1])
        return list(dict.fromkeys(c for c in candidates if c != value))


@dataclass(frozen=True, slots=True)
class ListStrategy(Strategy[list[Any]]):
    """Generates homogeneous lists using an element strategy."""

    elements: Strategy[Any]
    min_length: int = 0
    max_length: int = 12

    def draw(self, rng: random.Random) -> list[Any]:
        length = rng.randint(self.min_length, self.max_length)
        return [self.elements.draw(rng) for _ in range(length)]

    def shrink(self, value: list[Any]) -> list[list[Any]]:
        candidates: list[list[Any]] = []
        if self.min_length == 0 and value:
            candidates.append([])
        if len(value) > self.min_length:
            mid = max(self.min_length, len(value) // 2)
            candidates.append(value[:mid])
            candidates.append(value[len(value) - mid :])
            candidates.append(value[:-1])
        for idx, elem in enumerate(value):
            for smaller in self.elements.shrink(elem)[:2]:
                copy = list(value)
                copy[idx] = smaller
                candidates.append(copy)
        return candidates


@dataclass(frozen=True, slots=True)
class DictStrategy(Strategy[dict[Any, Any]]):
    """Generates dictionaries from key and value strategies."""

    keys: Strategy[Any]
    values: Strategy[Any]
    min_size: int = 0
    max_size: int = 8

    def draw(self, rng: random.Random) -> dict[Any, Any]:
        target = rng.randint(self.min_size, self.max_size)
        result: dict[Any, Any] = {}
        attempts = 0
        while len(result) < target and attempts < target * 5 + 5:
            attempts += 1
            result[self.keys.draw(rng)] = self.values.draw(rng)
        return result

    def shrink(self, value: dict[Any, Any]) -> list[dict[Any, Any]]:
        if len(value) <= self.min_size:
            return []
        items = list(value.items())
        candidates: list[dict[Any, Any]] = []
        if self.min_size == 0:
            candidates.append({})
        candidates.append(dict(items[: max(self.min_size, len(items) // 2)]))
        candidates.append(dict(items[:-1]))
        return candidates


@dataclass(frozen=True, slots=True)
class OptionalStrategy(Strategy[Any]):
    """Generates ``None`` with probability ``none_probability`` or values from ``inner``."""

    inner: Strategy[Any]
    none_probability: float = 0.2

    def draw(self, rng: random.Random) -> Any:
        if rng.random() < self.none_probability:
            return None
        return self.inner.draw(rng)

    def shrink(self, value: Any) -> list[Any]:
        if value is None:
            return []
        return [None, *self.inner.shrink(value)]


@dataclass(frozen=True, slots=True)
class ChoiceStrategy(Strategy[T]):
    """Generates values selected uniformly from a fixed sequence."""

    choices: tuple[T, ...]

    def __post_init__(self) -> None:
        if not self.choices:
            raise ValueError("ChoiceStrategy requires at least one choice")

    def draw(self, rng: random.Random) -> T:
        return rng.choice(self.choices)


@dataclass(frozen=True, slots=True)
class PropertyResult:
    """Outcome of executing a property check."""

    passed: bool
    examples_run: int
    seed: int
    counterexample: Any = None
    error: str | None = None
    shrink_steps: int = 0


class StrategyGenerator:
    """Infers property-based strategies from Python type annotations."""

    def from_type(self, tp: Any) -> Strategy[Any]:
        origin = get_origin(tp)
        args = get_args(tp)
        if origin in (Union, UnionType):
            non_none = [a for a in args if a is not NoneType]
            if len(non_none) == 1 and NoneType in args:
                return OptionalStrategy(self.from_type(non_none[0]))
            return ChoiceStrategy(tuple(non_none)).map(lambda _: None) if not non_none else self.from_type(non_none[0])
        if tp is bool:
            return BoolStrategy()
        if tp is int:
            return IntStrategy()
        if tp is float:
            return FloatStrategy()
        if tp is str:
            return StringStrategy()
        if tp is list or origin is list:
            return ListStrategy(self.from_type(args[0] if args else int))
        if tp is dict or origin is dict:
            key_tp = args[0] if len(args) > 0 else str
            val_tp = args[1] if len(args) > 1 else int
            return DictStrategy(self.from_type(key_tp), self.from_type(val_tp))
        return StringStrategy(max_length=16)


class PropertyRunner:
    """Runs deterministic property checks and shrinks failing counterexamples."""

    def __init__(self, *, examples: int = 100, seed: int = 42, max_shrink_steps: int = 40) -> None:
        self.examples = examples
        self.seed = seed
        self.max_shrink_steps = max_shrink_steps

    def check(self, strategy: Strategy[T], property_fn: Callable[[T], bool]) -> PropertyResult:
        rng = random.Random(self.seed)
        for index in range(1, self.examples + 1):
            sample = strategy.draw(rng)
            failed, err = self._evaluate(property_fn, sample)
            if failed:
                shrunk, steps = self._shrink_counterexample(strategy, property_fn, sample)
                return PropertyResult(
                    passed=False,
                    examples_run=index,
                    seed=self.seed,
                    counterexample=shrunk,
                    error=err,
                    shrink_steps=steps,
                )
        return PropertyResult(passed=True, examples_run=self.examples, seed=self.seed)

    def _shrink_counterexample(
        self,
        strategy: Strategy[T],
        property_fn: Callable[[T], bool],
        initial: T,
    ) -> tuple[T, int]:
        current = initial
        steps = 0
        while steps < self.max_shrink_steps:
            improved = False
            for candidate in strategy.shrink(current):
                failed, _ = self._evaluate(property_fn, candidate)
                if failed:
                    current = candidate
                    steps += 1
                    improved = True
                    break
            if not improved:
                break
        return current, steps

    @staticmethod
    def _evaluate(property_fn: Callable[[T], bool], value: T) -> tuple[bool, str | None]:
        try:
            ok = bool(property_fn(value))
            return (not ok, None if ok else "Property returned False")
        except Exception as exc:  # noqa: BLE001
            return (True, f"{type(exc).__name__}: {exc}")
