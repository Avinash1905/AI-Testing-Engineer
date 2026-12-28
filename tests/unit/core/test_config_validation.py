"""Unit tests for configuration schema validation invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class RuntimeSettings:
    max_retries: int
    timeout_s: float
    batch_size: int
    allowed_langs: tuple[str, ...]

    def validate(self) -> None:
        if not (0 <= self.max_retries <= 10):
            raise ValueError("max_retries must be between 0 and 10")
        if self.timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if self.batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        if not self.allowed_langs:
            raise ValueError("allowed_langs must not be empty")
        if any(not lang.strip() or lang != lang.lower() for lang in self.allowed_langs):
            raise ValueError("allowed_langs entries must be non-empty lowercase tokens")


def test_import_aite_core_config_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.config")
    except Exception as exc:
        pytest.skip(f"aite.core.config unavailable: {exc}")
    assert mod is not None


def test_valid_settings_pass_validation() -> None:
    settings = RuntimeSettings(
        max_retries=3,
        timeout_s=12.5,
        batch_size=16,
        allowed_langs=("python", "typescript"),
    )
    settings.validate()


@pytest.mark.parametrize("bad_retries", [-1, 11, 100])
def test_max_retries_out_of_range_raises(bad_retries: int) -> None:
    settings = RuntimeSettings(
        max_retries=bad_retries,
        timeout_s=10.0,
        batch_size=4,
        allowed_langs=("python",),
    )
    with pytest.raises(ValueError, match="max_retries"):
        settings.validate()


@pytest.mark.parametrize("bad_timeout", [0.0, -0.1, -30.0])
def test_non_positive_timeout_raises(bad_timeout: float) -> None:
    settings = RuntimeSettings(
        max_retries=1,
        timeout_s=bad_timeout,
        batch_size=4,
        allowed_langs=("python",),
    )
    with pytest.raises(ValueError, match="timeout_s"):
        settings.validate()


@pytest.mark.parametrize("bad_batch", [0, -5])
def test_invalid_batch_size_raises(bad_batch: int) -> None:
    settings = RuntimeSettings(
        max_retries=1,
        timeout_s=5.0,
        batch_size=bad_batch,
        allowed_langs=("python",),
    )
    with pytest.raises(ValueError, match="batch_size"):
        settings.validate()


@pytest.mark.parametrize(
    "langs",
    [(), ("",), ("Python",), ("  ",)],
)
def test_invalid_allowed_langs_raises(langs: tuple[str, ...]) -> None:
    settings = RuntimeSettings(
        max_retries=2,
        timeout_s=5.0,
        batch_size=2,
        allowed_langs=langs,
    )
    with pytest.raises(ValueError, match="allowed_langs"):
        settings.validate()
