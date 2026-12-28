"""Deterministic RNG and identifier seeders for reproducible test fixtures."""

from __future__ import annotations

import hashlib
import random
import string
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Sequence, TypeVar

T = TypeVar("T")

_CROCKFORD_BASE32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def derive_seed(*parts: object) -> int:
    """Derive a stable 64-bit integer seed from arbitrary label parts."""
    digest = hashlib.sha256("::".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass(frozen=True, slots=True)
class SeedSnapshot:
    """Captures the internal state of a :class:`DeterministicRNG` for replay."""

    seed: int
    random_state: object
    counter: int


class DeterministicRNG:
    """Isolated PRNG wrapper producing reproducible primitives, choices, and tokens."""

    def __init__(self, seed: int | str = 42) -> None:
        self._seed = seed if isinstance(seed, int) else derive_seed(seed)
        self._rng = random.Random(self._seed)
        self._draws = 0

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def draws(self) -> int:
        return self._draws

    def fork(self, namespace: str) -> DeterministicRNG:
        """Create an independent child RNG deterministically derived from ``namespace``."""
        return DeterministicRNG(derive_seed(self._seed, namespace))

    def snapshot(self) -> SeedSnapshot:
        """Save current RNG state so later calls can rewind cleanly."""
        return SeedSnapshot(
            seed=self._seed,
            random_state=self._rng.getstate(),
            counter=self._draws,
        )

    def restore(self, snap: SeedSnapshot) -> None:
        """Restore RNG state from a prior :class:`SeedSnapshot`."""
        self._seed = snap.seed
        self._rng.setstate(snap.random_state)  # type: ignore[arg-type]
        self._draws = snap.counter

    def reset(self) -> None:
        """Reset generator back to its initial seed."""
        self._rng.seed(self._seed)
        self._draws = 0

    def randint(self, low: int, high: int) -> int:
        self._draws += 1
        return self._rng.randint(low, high)

    def uniform(self, low: float, high: float) -> float:
        self._draws += 1
        return self._rng.uniform(low, high)

    def boolean(self, true_probability: float = 0.5) -> bool:
        if not 0.0 <= true_probability <= 1.0:
            raise ValueError("true_probability must be in [0.0, 1.0]")
        self._draws += 1
        return self._rng.random() < true_probability

    def choice(self, items: Sequence[T]) -> T:
        if not items:
            raise ValueError("Cannot choose from an empty sequence")
        self._draws += 1
        return self._rng.choice(items)

    def sample(self, items: Sequence[T], k: int) -> list[T]:
        self._draws += 1
        return self._rng.sample(items, k)

    def shuffle(self, items: list[T]) -> list[T]:
        self._draws += 1
        self._rng.shuffle(items)
        return items

    def token_hex(self, num_bytes: int = 16) -> str:
        if num_bytes < 1:
            raise ValueError("num_bytes must be >= 1")
        self._draws += 1
        return self._rng.getrandbits(num_bytes * 8).to_bytes(num_bytes, "big").hex()

    def token_alnum(self, length: int = 12) -> str:
        if length < 1:
            raise ValueError("length must be >= 1")
        self._draws += 1
        alphabet = string.ascii_letters + string.digits
        return "".join(self._rng.choice(alphabet) for _ in range(length))

    def bytes(self, count: int) -> bytes:
        if count < 0:
            raise ValueError("count cannot be negative")
        self._draws += 1
        if count == 0:
            return b""
        return self._rng.getrandbits(count * 8).to_bytes(count, "big")


class IdSeeder:
    """Produces deterministic UUIDs, sequential prefixed IDs, and sortable ULID-like IDs."""

    def __init__(self, seed: int | str = 42, epoch_ms_start: int = 1_767_225_600_000) -> None:
        self._rng = DeterministicRNG(seed)
        self._counters: dict[str, int] = {}
        self._epoch_ms = epoch_ms_start

    def uuid4(self) -> uuid.UUID:
        """Generate a deterministic RFC 4122 version-4 UUID."""
        raw = bytearray(self._rng.bytes(16))
        raw[6] = (raw[6] & 0x0F) | 0x40  # version 4
        raw[8] = (raw[8] & 0x3F) | 0x80  # variant RFC 4122
        return uuid.UUID(bytes=bytes(raw))

    def uuid_str(self) -> str:
        """Return a deterministic UUIDv4 formatted as a lowercase string."""
        return str(self.uuid4())

    def next_int(self, namespace: str = "default", start: int = 1) -> int:
        """Return a monotonically increasing integer ID scoped to ``namespace``."""
        current = self._counters.get(namespace, start - 1) + 1
        self._counters[namespace] = current
        return current

    def prefixed_id(self, prefix: str, width: int = 6, namespace: str | None = None) -> str:
        """Generate a padded sequential ID such as ``usr_000001``."""
        ns = namespace or prefix
        num = self.next_int(ns)
        return f"{prefix}_{num:0{width}d}"

    def ulid_like(self, step_ms: int = 1) -> str:
        """Generate a 26-char Crockford Base32 lexicographically sortable ID."""
        timestamp_ms = self._epoch_ms
        self._epoch_ms += max(0, step_ms)
        ts_val = timestamp_ms & ((1 << 48) - 1)
        rand_val = int.from_bytes(self._rng.bytes(10), "big")
        combined = (ts_val << 80) | rand_val
        chars: list[str] = []
        for _ in range(26):
            chars.append(_CROCKFORD_BASE32[combined & 0x1F])
            combined >>= 5
        return "".join(reversed(chars))

    def reset(self) -> None:
        """Reset RNG state and all sequential counters."""
        self._rng.reset()
        self._counters.clear()


@contextmanager
def seeded_global_random(seed: int | str) -> Iterator[int]:
    """Temporarily seed Python's module-level ``random`` and restore state on exit."""
    numeric = seed if isinstance(seed, int) else derive_seed(seed)
    saved_state = random.getstate()
    random.seed(numeric)
    try:
        yield numeric
    finally:
        random.setstate(saved_state)
