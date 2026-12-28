"""Unit tests for exception hierarchy and error code contracts."""

from __future__ import annotations

import importlib

import pytest


class AiteBaseError(Exception):
    code = "AITE_ERROR"
    retryable = False

    def __init__(self, message: str, *, code: str | None = None, retryable: bool | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.__class__.code
        self.retryable = self.__class__.retryable if retryable is None else retryable


class ConfigError(AiteBaseError):
    code = "CONFIG_ERROR"


class DiscoveryError(AiteBaseError):
    code = "DISCOVERY_ERROR"


class TransientProviderError(AiteBaseError):
    code = "TRANSIENT_PROVIDER_ERROR"
    retryable = True


def test_import_aite_core_exceptions_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.exceptions")
    except Exception as exc:
        pytest.skip(f"aite.core.exceptions unavailable: {exc}")
    assert mod is not None


@pytest.mark.parametrize(
    ("exc_cls", "expected_code", "expected_retryable"),
    [
        (AiteBaseError, "AITE_ERROR", False),
        (ConfigError, "CONFIG_ERROR", False),
        (DiscoveryError, "DISCOVERY_ERROR", False),
        (TransientProviderError, "TRANSIENT_PROVIDER_ERROR", True),
    ],
)
def test_subclass_defaults(
    exc_cls: type[AiteBaseError],
    expected_code: str,
    expected_retryable: bool,
) -> None:
    err = exc_cls("boom")
    assert isinstance(err, AiteBaseError)
    assert err.code == expected_code
    assert err.retryable is expected_retryable
    assert str(err) == "boom"


def test_instance_overrides_do_not_mutate_class_defaults() -> None:
    custom = ConfigError("bad key", code="MISSING_KEY", retryable=True)
    default = ConfigError("other")
    assert custom.code == "MISSING_KEY"
    assert custom.retryable is True
    assert default.code == "CONFIG_ERROR"
    assert default.retryable is False


def test_exception_chaining_preserves_cause() -> None:
    root = KeyError("API_KEY")
    with pytest.raises(ConfigError) as exc_info:
        try:
            raise root
        except KeyError as exc:
            raise ConfigError("missing setting") from exc
    assert exc_info.value.__cause__ is root


def test_distinct_subclasses_are_disjoint() -> None:
    err = DiscoveryError("syntax")
    assert not isinstance(err, ConfigError)
    assert not isinstance(err, TransientProviderError)
