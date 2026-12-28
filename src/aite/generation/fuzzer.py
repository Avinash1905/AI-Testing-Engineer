"""Mutation-based structured input fuzzer with crash deduplication and shrinking."""

from __future__ import annotations

import copy
import random
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence


@dataclass(frozen=True, slots=True)
class FuzzConfig:
    """Configuration parameters governing a fuzzing campaign."""

    iterations: int = 200
    seed: int = 1337
    max_mutations_per_input: int = 4
    max_shrink_steps: int = 60
    max_depth: int = 6
    expected_exceptions: tuple[type[BaseException], ...] = ()


@dataclass(frozen=True, slots=True)
class FuzzCrash:
    """Deduplicated crash discovered during fuzzing."""

    signature: str
    exception_type: str
    message: str
    raw_input: Any
    minimized_input: Any
    shrink_steps: int


@dataclass(frozen=True, slots=True)
class FuzzReport:
    """Summary of a completed fuzzing run."""

    iterations: int
    seed: int
    unique_crashes: tuple[FuzzCrash, ...] = field(default_factory=tuple)
    corpus_size: int = 0

    @property
    def has_crashes(self) -> bool:
        return bool(self.unique_crashes)


class InputMutator:
    """Applies structure-preserving and havoc mutations to JSON-like Python values."""

    _EDGE_INTS = (0, -1, 1, 2**31 - 1, -(2**31), 2**63 - 1)
    _EDGE_STRINGS = ("", " ", "\x00", "'\"\\", "a" * 256, "🔥", "../secret", "NaN")

    def __init__(self, rng: random.Random, *, max_depth: int = 6) -> None:
        self.rng = rng
        self.max_depth = max_depth

    def mutate(self, value: Any, *, rounds: int = 1) -> Any:
        current = copy.deepcopy(value)
        for _ in range(max(1, rounds)):
            current = self._mutate_once(current, depth=0)
        return current

    def _mutate_once(self, value: Any, depth: int) -> Any:
        if depth >= self.max_depth:
            return self.rng.choice([None, 0, "", [], {}])

        if isinstance(value, bool):
            return self.rng.choice([not value, None, 0, 1])
        if isinstance(value, int):
            op = self.rng.choice(["edge", "flip", "delta", "type_swap"])
            if op == "edge":
                return self.rng.choice(self._EDGE_INTS)
            if op == "flip":
                return value ^ (1 << self.rng.randint(0, 15))
            if op == "delta":
                return value + self.rng.randint(-100, 100)
            return self.rng.choice([str(value), float(value), None])
        if isinstance(value, float):
            return self.rng.choice([0.0, -0.0, float("inf"), float("-inf"), float("nan"), value * -2.0])
        if isinstance(value, str):
            return self._mutate_str(value)
        if isinstance(value, list):
            return self._mutate_list(value, depth)
        if isinstance(value, dict):
            return self._mutate_dict(value, depth)
        return self.rng.choice([None, "", 0])

    def _mutate_str(self, value: str) -> Any:
        op = self.rng.choice(["edge", "repeat", "truncate", "splice", "flip_char"])
        if op == "edge":
            return self.rng.choice(self._EDGE_STRINGS)
        if op == "repeat":
            return (value or "x") * self.rng.randint(2, 12)
        if op == "truncate" and value:
            return value[: self.rng.randint(0, len(value) - 1)]
        if op == "splice":
            return value + self.rng.choice(["\n", "\x00", "!", "✓"])
        if op == "flip_char" and value:
            idx = self.rng.randrange(len(value))
            replacement = chr(max(32, (ord(value[idx]) + self.rng.randint(1, 20)) % 126))
            return value[:idx] + replacement + value[idx + 1 :]
        return ""

    def _mutate_list(self, value: list[Any], depth: int) -> Any:
        op = self.rng.choice(["modify", "append", "drop", "duplicate", "clear"])
        out = list(value)
        if op == "clear":
            return []
        if op == "drop" and out:
            out.pop(self.rng.randrange(len(out)))
            return out
        if op == "duplicate" and out:
            out.append(copy.deepcopy(self.rng.choice(out)))
            return out
        if op == "append":
            out.append(self.rng.choice([None, 0, "", {}, []]))
            return out
        if out:
            idx = self.rng.randrange(len(out))
            out[idx] = self._mutate_once(out[idx], depth + 1)
            return out
        return [self.rng.choice([0, "", None])]

    def _mutate_dict(self, value: dict[Any, Any], depth: int) -> Any:
        op = self.rng.choice(["modify", "drop_key", "add_key", "null_value", "clear"])
        out = dict(value)
        if op == "clear":
            return {}
        if op == "drop_key" and out:
            out.pop(self.rng.choice(list(out.keys())))
            return out
        if op == "add_key":
            out[f"fuzz_key_{self.rng.randint(0, 99)}"] = self.rng.choice([None, 0, "", []])
            return out
        if op == "null_value" and out:
            out[self.rng.choice(list(out.keys()))] = None
            return out
        if out:
            key = self.rng.choice(list(out.keys()))
            out[key] = self._mutate_once(out[key], depth + 1)
            return out
        return {"fuzz": None}


class InputShrinker:
    """Delta-debugging shrinker reducing crashing structured inputs."""

    def __init__(self, *, max_steps: int = 60) -> None:
        self.max_steps = max_steps

    def shrink(self, value: Any, predicate: Callable[[Any], bool]) -> tuple[Any, int]:
        """Return ``(minimal_input, steps)`` while preserving ``predicate(candidate)``."""
        current = copy.deepcopy(value)
        steps = 0
        while steps < self.max_steps:
            improved = False
            for candidate in self._candidates(current):
                if predicate(candidate):
                    current = candidate
                    steps += 1
                    improved = True
                    break
            if not improved:
                break
        return current, steps

    def _candidates(self, value: Any) -> list[Any]:
        cands: list[Any] = []
        if isinstance(value, dict):
            if value:
                cands.append({})
            keys = list(value.keys())
            if len(keys) > 1:
                mid = len(keys) // 2
                cands.append({k: value[k] for k in keys[:mid]})
                cands.append({k: value[k] for k in keys[mid:]})
            for k in keys:
                dropped = {kk: vv for kk, vv in value.items() if kk != k}
                cands.append(dropped)
            for k, v in value.items():
                for smaller in self._candidates(v)[:3]:
                    updated = dict(value)
                    updated[k] = smaller
                    cands.append(updated)
        elif isinstance(value, list):
            if value:
                cands.append([])
            if len(value) > 1:
                mid = len(value) // 2
                cands.append(value[:mid])
                cands.append(value[mid:])
            for idx in range(len(value)):
                cands.append(value[:idx] + value[idx + 1 :])
            for idx, item in enumerate(value):
                for smaller in self._candidates(item)[:2]:
                    updated = list(value)
                    updated[idx] = smaller
                    cands.append(updated)
        elif isinstance(value, str) and value:
            cands.extend(["", value[: len(value) // 2], value[:-1]])
        elif isinstance(value, int) and not isinstance(value, bool) and value != 0:
            cands.extend([0, value // 2])
        return cands


class StructuredFuzzer:
    """Runs mutational fuzzing campaigns against a Python callable."""

    def __init__(self, config: FuzzConfig | None = None) -> None:
        self.config = config or FuzzConfig()

    def fuzz(
        self,
        target: Callable[[Any], Any],
        seeds: Sequence[Any],
    ) -> FuzzReport:
        if not seeds:
            raise ValueError("seeds must contain at least one baseline input")
        rng = random.Random(self.config.seed)
        mutator = InputMutator(rng, max_depth=self.config.max_depth)
        shrinker = InputShrinker(max_steps=self.config.max_shrink_steps)
        corpus = [copy.deepcopy(seed) for seed in seeds]
        crashes: dict[str, FuzzCrash] = {}

        for _ in range(self.config.iterations):
            base = rng.choice(corpus)
            rounds = rng.randint(1, self.config.max_mutations_per_input)
            payload = mutator.mutate(base, rounds=rounds)
            exc = self._invoke(target, payload)
            if exc is None:
                if len(corpus) < 64:
                    corpus.append(payload)
                continue
            signature = self._crash_signature(exc)
            if signature in crashes:
                continue

            def _reproduces(cand: Any, sig: str = signature) -> bool:
                err = self._invoke(target, cand)
                return err is not None and self._crash_signature(err) == sig

            minimized, steps = shrinker.shrink(payload, _reproduces)
            crashes[signature] = FuzzCrash(
                signature=signature,
                exception_type=type(exc).__name__,
                message=str(exc),
                raw_input=payload,
                minimized_input=minimized,
                shrink_steps=steps,
            )

        return FuzzReport(
            iterations=self.config.iterations,
            seed=self.config.seed,
            unique_crashes=tuple(crashes.values()),
            corpus_size=len(corpus),
        )

    def _invoke(self, target: Callable[[Any], Any], payload: Any) -> BaseException | None:
        try:
            target(copy.deepcopy(payload))
            return None
        except self.config.expected_exceptions:
            return None
        except Exception as exc:  # noqa: BLE001
            return exc

    @staticmethod
    def _crash_signature(exc: BaseException) -> str:
        tb = traceback.extract_tb(exc.__traceback__)
        if tb:
            frame = tb[-1]
            return f"{type(exc).__name__}@{frame.filename}:{frame.lineno}:{frame.name}"
        return f"{type(exc).__name__}@unknown"
