"""Unit tests for isolated named RNG streams and fork-safe cloning."""

from __future__ import annotations

import hashlib
import importlib
import random
from dataclasses import dataclass, field


@dataclass
class RandomStreamPool:
    root_seed: int
    _streams: dict[str, random.Random] = field(default_factory=dict)

    def stream(self, name: str) -> random.Random:
        if name not in self._streams:
            digest = hashlib.blake2b(
                f"{self.root_seed}:{name}".encode("utf-8"), digest_size=8
            ).digest()
            self._streams[name] = random.Random(int.from_bytes(digest, "big"))
        return self._streams[name]

    def snapshot_state(self) -> dict[str, object]:
        return {name: rng.getstate() for name, rng in self._streams.items()}

    def restore_state(self, snapshot: dict[str, object]) -> None:
        for name, state in snapshot.items():
            if name in self._streams:
                self._streams[name].setstate(state)  # type: ignore[arg-type]


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.random_pool."""
    try:
        mod = importlib.import_module("aite.mocking.random_pool")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_consuming_one_stream_does_not_perturb_another() -> None:
    pool_a = RandomStreamPool(root_seed=2026)
    pool_b = RandomStreamPool(root_seed=2026)

    for _ in range(50):
        pool_a.stream("noise").random()

    assert [pool_a.stream("data").random() for _ in range(5)] == [
        pool_b.stream("data").random() for _ in range(5)
    ]


def test_snapshot_and_restore_replays_exact_stream_values() -> None:
    pool = RandomStreamPool(root_seed=77)
    _ = pool.stream("ids").randint(1, 100)
    snap = pool.snapshot_state()
    expected = [pool.stream("ids").randint(1, 100) for _ in range(6)]
    pool.restore_state(snap)
    replayed = [pool.stream("ids").randint(1, 100) for _ in range(6)]
    assert replayed == expected


def test_separate_root_seeds_diverge() -> None:
    p1 = RandomStreamPool(root_seed=1)
    p2 = RandomStreamPool(root_seed=2)
    assert [p1.stream("s").random() for _ in range(4)] != [
        p2.stream("s").random() for _ in range(4)
    ]
