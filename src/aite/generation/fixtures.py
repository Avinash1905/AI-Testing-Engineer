"""Deterministic data-factory builder and dependency-aware fixture registry."""

from __future__ import annotations

import copy
import itertools
import random
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Generic, Iterator, Mapping, Sequence, TypeVar

T = TypeVar("T")
FieldBuilder = Callable[["BuildContext"], Any]
TraitMutator = Callable[[dict[str, Any], "BuildContext"], None]


class SequenceCounter:
    """Thread-agnostic deterministic counter generating monotonic sequence IDs."""

    def __init__(self, start: int = 1) -> None:
        self._start = start
        self._iter = itertools.count(start)

    def next(self) -> int:
        return next(self._iter)

    def reset(self) -> None:
        self._iter = itertools.count(self._start)


@dataclass(slots=True)
class BuildContext:
    """Execution context exposed to factory field builders and traits."""

    sequence: int
    rng: random.Random
    overrides: Mapping[str, Any] = field(default_factory=dict)


class DataFactory(Generic[T]):
    """Composable factory creating typed dicts or objects with traits and sequences."""

    def __init__(
        self,
        name: str,
        defaults: Mapping[str, Any],
        *,
        constructor: Callable[[dict[str, Any]], T] | None = None,
        seed: int = 101,
    ) -> None:
        self.name = name
        self._defaults = dict(defaults)
        self._constructor = constructor
        self._traits: dict[str, TraitMutator] = {}
        self._counter = SequenceCounter(1)
        self._seed = seed
        self._rng = random.Random(seed)

    def trait(self, trait_name: str, mutator: TraitMutator | Mapping[str, Any]) -> DataFactory[T]:
        """Register a named trait modifier (callable or dict patch)."""
        if isinstance(mutator, Mapping):
            patch = dict(mutator)

            def _apply_patch(payload: dict[str, Any], _ctx: BuildContext) -> None:
                payload.update(copy.deepcopy(patch))

            self._traits[trait_name] = _apply_patch
        else:
            self._traits[trait_name] = mutator
        return self

    def build(
        self,
        *traits: str,
        overrides: Mapping[str, Any] | None = None,
    ) -> T:
        """Build a single instance applying defaults, traits, and explicit overrides."""
        ctx = BuildContext(
            sequence=self._counter.next(),
            rng=self._rng,
            overrides=overrides or {},
        )
        payload: dict[str, Any] = {}
        for key, value in self._defaults.items():
            payload[key] = value(ctx) if callable(value) else copy.deepcopy(value)

        for trait_name in traits:
            if trait_name not in self._traits:
                raise KeyError(f"Unknown trait '{trait_name}' on factory '{self.name}'")
            self._traits[trait_name](payload, ctx)

        if overrides:
            payload.update(copy.deepcopy(dict(overrides)))

        if self._constructor is not None:
            return self._constructor(payload)
        return payload  # type: ignore[return-value]

    def build_batch(
        self,
        count: int,
        *traits: str,
        overrides: Mapping[str, Any] | None = None,
    ) -> list[T]:
        """Build ``count`` distinct instances deterministically."""
        if count < 0:
            raise ValueError("count must be non-negative")
        return [self.build(*traits, overrides=overrides) for _ in range(count)]

    def reset(self) -> None:
        """Reset sequence counters and RNG back to initial seed."""
        self._counter.reset()
        self._rng = random.Random(self._seed)

    @property
    def traits(self) -> tuple[str, ...]:
        return tuple(sorted(self._traits))


@dataclass(frozen=True, slots=True)
class FixtureSpec:
    """Definition of a reusable test fixture with optional teardown."""

    name: str
    setup: Callable[[Mapping[str, Any]], Any]
    teardown: Callable[[Any], None] | None = None
    depends_on: tuple[str, ...] = ()
    scope: str = "function"


class FixtureRegistry:
    """Resolves, caches, and tears down interdependent test fixtures."""

    def __init__(self) -> None:
        self._specs: dict[str, FixtureSpec] = {}
        self._session_cache: dict[str, Any] = {}
        self._session_teardowns: list[tuple[str, Callable[[Any], None], Any]] = []

    def register(self, spec: FixtureSpec, *, overwrite: bool = False) -> None:
        if spec.name in self._specs and not overwrite:
            raise ValueError(f"Fixture '{spec.name}' is already registered")
        if spec.scope not in ("function", "session"):
            raise ValueError(f"Unsupported fixture scope: '{spec.scope}'")
        self._specs[spec.name] = spec

    @contextmanager
    def acquire(self, names: Sequence[str]) -> Iterator[dict[str, Any]]:
        """Acquire requested fixtures and their dependencies, tearing down function scopes on exit."""
        resolved: dict[str, Any] = {}
        local_teardowns: list[tuple[Callable[[Any], None], Any]] = []
        visiting: set[str] = set()

        def _load(name: str) -> Any:
            if name in resolved:
                return resolved[name]
            if name in self._session_cache:
                resolved[name] = self._session_cache[name]
                return resolved[name]
            if name not in self._specs:
                raise KeyError(f"Unknown fixture: '{name}'")
            if name in visiting:
                raise ValueError(f"Circular fixture dependency detected involving '{name}'")
            visiting.add(name)
            spec = self._specs[name]
            deps = {dep: _load(dep) for dep in spec.depends_on}
            visiting.remove(name)

            instance = spec.setup(deps)
            resolved[name] = instance
            if spec.scope == "session":
                self._session_cache[name] = instance
                if spec.teardown is not None:
                    self._session_teardowns.append((name, spec.teardown, instance))
            elif spec.teardown is not None:
                local_teardowns.append((spec.teardown, instance))
            return instance

        try:
            for name in names:
                _load(name)
            yield resolved
        finally:
            for teardown_fn, instance in reversed(local_teardowns):
                teardown_fn(instance)

    def close_session(self) -> None:
        """Tear down all cached session-scoped fixtures in LIFO order."""
        try:
            for _name, teardown_fn, instance in reversed(self._session_teardowns):
                teardown_fn(instance)
        finally:
            self._session_teardowns.clear()
            self._session_cache.clear()
