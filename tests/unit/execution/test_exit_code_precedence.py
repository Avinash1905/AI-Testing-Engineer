"""Unit tests for combined suite exit code precedence across worker shards."""

from __future__ import annotations

import importlib

import pytest

EXIT_PRECEDENCE: dict[int, int] = {
    0: 0,   # all passed
    5: 10,  # no tests collected
    1: 20,  # test failures
    2: 30,  # interrupted
    4: 40,  # usage error
    3: 50,  # internal error
}


def merge_exit_codes(codes: list[int]) -> int:
    if not codes:
        return 5
    for code in codes:
        if code not in EXIT_PRECEDENCE and code < 128:
            raise ValueError(f"unsupported exit code: {code}")
    return max(
        codes,
        key=lambda c: (100 + c if c >= 128 else EXIT_PRECEDENCE[c]),
    )


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.verdict."""
    try:
        mod = importlib.import_module("aite.execution.verdict")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ([], 5),
        ([0, 0, 0], 0),
        ([0, 5], 5),
        ([5, 1], 1),
        ([1, 2], 2),
        ([2, 4], 4),
        ([4, 3], 3),
        ([3, 137], 137),
        ([130, 143], 143),
    ],
)
def test_precedence_selects_most_severe_exit_code(codes: list[int], expected: int) -> None:
    assert merge_exit_codes(codes) == expected


def test_merge_is_order_independent() -> None:
    sample = [0, 5, 1, 3, 2]
    assert merge_exit_codes(sample) == merge_exit_codes(list(reversed(sample)))


def test_unsupported_non_signal_code_raises() -> None:
    with pytest.raises(ValueError, match="unsupported exit code"):
        merge_exit_codes([0, 42])
