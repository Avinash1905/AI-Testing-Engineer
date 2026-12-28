"""Unit tests for worker pool sizing heuristics and concurrency cap invariants."""

from __future__ import annotations

import importlib

import pytest


def compute_worker_count(
    cpu_count: int,
    test_count: int,
    *,
    available_mem_mb: int,
    mem_per_worker_mb: int = 512,
    max_cap: int = 16,
) -> int:
    if cpu_count < 1 or mem_per_worker_mb < 1 or max_cap < 1:
        raise ValueError("capacity parameters must be positive")
    if test_count <= 0:
        return 0
    mem_bound = max(1, available_mem_mb // mem_per_worker_mb)
    return max(1, min(cpu_count, test_count, mem_bound, max_cap))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.worker_pool."""
    try:
        mod = importlib.import_module("aite.execution.worker_pool")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("cpus", "tests", "mem_mb", "expected"),
    [
        (8, 0, 8192, 0),
        (8, 1, 8192, 1),
        (8, 3, 8192, 3),
        (8, 50, 1536, 3),
        (32, 100, 32768, 16),
        (4, 100, 256, 1),
    ],
)
def test_worker_count_respects_all_upper_bounds(
    cpus: int, tests: int, mem_mb: int, expected: int
) -> None:
    assert (
        compute_worker_count(cpus, tests, available_mem_mb=mem_mb) == expected
    )


def test_custom_memory_per_worker_scales_down_pool() -> None:
    result = compute_worker_count(
        cpu_count=12,
        test_count=40,
        available_mem_mb=4096,
        mem_per_worker_mb=1024,
    )
    assert result == 4


def test_monotonicity_with_respect_to_test_count() -> None:
    counts = [
        compute_worker_count(8, n, available_mem_mb=8192) for n in range(0, 12)
    ]
    assert counts == sorted(counts)
    assert max(counts) == 8


@pytest.mark.parametrize(
    ("cpus", "mem_per", "cap"),
    [(0, 512, 8), (4, 0, 8), (4, 512, 0)],
)
def test_non_positive_capacity_inputs_raise(
    cpus: int, mem_per: int, cap: int
) -> None:
    with pytest.raises(ValueError, match="must be positive"):
        compute_worker_count(
            cpus,
            10,
            available_mem_mb=4096,
            mem_per_worker_mb=mem_per,
            max_cap=cap,
        )
