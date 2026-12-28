"""Foundational mock specification, call ledger, and verification helpers."""

from __future__ import annotations

import inspect
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence


class VerificationError(AssertionError):
    """Raised when recorded mock calls violate configured expectations."""


@dataclass(frozen=True, slots=True)
class CallRecord:
    """Immutable snapshot of a single invocation recorded in a :class:`CallLedger`."""

    target: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    return_value: Any = None
    exception: BaseException | None = None
    timestamp: float = field(default_factory=time.time)
    sequence_id: int = 0

    def matches(
        self,
        target: str | None = None,
        args: tuple[Any, ...] | None = None,
        kwargs_subset: Mapping[str, Any] | None = None,
    ) -> bool:
        """Return True if this call matches all specified filter constraints."""
        if target is not None and self.target != target:
            return False
        if args is not None and self.args != args:
            return False
        if kwargs_subset is not None:
            for key, expected in kwargs_subset.items():
                if key not in self.kwargs or self.kwargs[key] != expected:
                    return False
        return True


class CallLedger:
    """Thread-safe chronological log of invocations with query and assertion helpers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: list[CallRecord] = []

    def record(
        self,
        target: str,
        args: tuple[Any, ...] = (),
        kwargs: Mapping[str, Any] | None = None,
        return_value: Any = None,
        exception: BaseException | None = None,
    ) -> CallRecord:
        """Append a call record and return it with its assigned sequence ID."""
        with self._lock:
            entry = CallRecord(
                target=target,
                args=tuple(args),
                kwargs=dict(kwargs or {}),
                return_value=return_value,
                exception=exception,
                sequence_id=len(self._records) + 1,
            )
            self._records.append(entry)
            return entry

    def all_calls(self) -> tuple[CallRecord, ...]:
        """Return a snapshot tuple of all recorded calls in order."""
        with self._lock:
            return tuple(self._records)

    def calls_for(self, target: str) -> tuple[CallRecord, ...]:
        """Return recorded calls targeting ``target``."""
        with self._lock:
            return tuple(r for r in self._records if r.target == target)

    def find(
        self,
        target: str | None = None,
        args: tuple[Any, ...] | None = None,
        kwargs_subset: Mapping[str, Any] | None = None,
    ) -> tuple[CallRecord, ...]:
        """Return calls matching all non-None criteria."""
        with self._lock:
            return tuple(
                r for r in self._records if r.matches(target, args, kwargs_subset)
            )

    def count(self, target: str | None = None) -> int:
        """Count total calls or calls targeting ``target``."""
        if target is None:
            with self._lock:
                return len(self._records)
        return len(self.calls_for(target))

    def clear(self) -> None:
        """Remove all recorded calls."""
        with self._lock:
            self._records.clear()

    def assert_called_times(self, target: str, expected: int) -> None:
        """Assert that ``target`` was called exactly ``expected`` times."""
        actual = self.count(target)
        if actual != expected:
            raise VerificationError(
                f"Expected {target!r} to be called {expected} time(s), got {actual}"
            )

    def assert_called_with(
        self,
        target: str,
        args: tuple[Any, ...] | None = None,
        kwargs_subset: Mapping[str, Any] | None = None,
    ) -> CallRecord:
        """Assert at least one call matches and return the first matching record."""
        matches = self.find(target=target, args=args, kwargs_subset=kwargs_subset)
        if not matches:
            raise VerificationError(
                f"No call to {target!r} matched args={args!r}, kwargs={kwargs_subset!r}"
            )
        return matches[0]


@dataclass(slots=True)
class Expectation:
    """Stubbed behavior and expected call cardinality for a single method."""

    method: str
    return_value: Any = None
    side_effect: Callable[..., Any] | BaseException | Sequence[Any] | None = None
    min_calls: int = 0
    max_calls: int | None = None
    _cursor: int = field(default=0, init=False, repr=False)

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        """Produce the configured response or raise the configured exception."""
        effect = self.side_effect
        if isinstance(effect, BaseException):
            raise effect
        if callable(effect):
            return effect(*args, **kwargs)
        if isinstance(effect, Sequence) and not isinstance(effect, (str, bytes)):
            if self._cursor >= len(effect):
                raise VerificationError(
                    f"Expectation sequence exhausted for {self.method!r} after {self._cursor} calls"
                )
            value = effect[self._cursor]
            self._cursor += 1
            if isinstance(value, BaseException):
                raise value
            return value
        return self.return_value


class MockSpec:
    """Validates mocked attribute access and call signatures against a real type."""

    def __init__(self, spec_cls: type[Any], strict_signatures: bool = True) -> None:
        self._spec_cls = spec_cls
        self._strict_signatures = strict_signatures

    @property
    def spec_type(self) -> type[Any]:
        return self._spec_cls

    def validate_method(self, name: str) -> Any:
        """Ensure ``name`` exists and is callable on the wrapped spec type."""
        if not hasattr(self._spec_cls, name):
            raise AttributeError(
                f"{self._spec_cls.__name__!r} has no attribute {name!r}"
            )
        attr = getattr(self._spec_cls, name)
        if not callable(attr):
            raise AttributeError(
                f"{self._spec_cls.__name__}.{name} is not callable"
            )
        return attr

    def validate_call(self, name: str, args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> None:
        """Validate ``args`` and ``kwargs`` against the spec method signature."""
        attr = self.validate_method(name)
        if not self._strict_signatures:
            return
        try:
            sig = inspect.signature(attr)
        except (TypeError, ValueError):
            return
        params = list(sig.parameters.values())
        # Drop leading 'self' or 'cls' for unbound descriptor inspection.
        if params and params[0].name in {"self", "cls"}:
            sig = sig.replace(parameters=params[1:])
        try:
            sig.bind(*args, **kwargs)
        except TypeError as exc:
            raise TypeError(f"Invalid call to {self._spec_cls.__name__}.{name}: {exc}") from exc


class StrictMock:
    """Spec-enforcing mock double backed by a :class:`CallLedger`."""

    def __init__(
        self,
        spec_cls: type[Any],
        ledger: CallLedger | None = None,
        strict_signatures: bool = True,
    ) -> None:
        object.__setattr__(self, "_spec", MockSpec(spec_cls, strict_signatures=strict_signatures))
        object.__setattr__(self, "_ledger", ledger or CallLedger())
        object.__setattr__(self, "_expectations", {})

    @property
    def ledger(self) -> CallLedger:
        return object.__getattribute__(self, "_ledger")

    def expect(
        self,
        method: str,
        return_value: Any = None,
        side_effect: Callable[..., Any] | BaseException | Sequence[Any] | None = None,
        min_calls: int = 0,
        max_calls: int | None = None,
    ) -> Expectation:
        """Register an expectation for ``method`` after validating against the spec."""
        spec: MockSpec = object.__getattribute__(self, "_spec")
        spec.validate_method(method)
        exp = Expectation(
            method=method,
            return_value=return_value,
            side_effect=side_effect,
            min_calls=min_calls,
            max_calls=max_calls,
        )
        expectations: dict[str, Expectation] = object.__getattribute__(self, "_expectations")
        expectations[method] = exp
        return exp

    def __getattr__(self, name: str) -> Callable[..., Any]:
        spec: MockSpec = object.__getattribute__(self, "_spec")
        ledger: CallLedger = object.__getattribute__(self, "_ledger")
        expectations: dict[str, Expectation] = object.__getattribute__(self, "_expectations")
        spec.validate_method(name)

        def _invoke(*args: Any, **kwargs: Any) -> Any:
            spec.validate_call(name, args, kwargs)
            exp = expectations.get(name)
            if exp is None:
                exc = VerificationError(
                    f"Unexpected call to {spec.spec_type.__name__}.{name}"
                )
                ledger.record(name, args, kwargs, exception=exc)
                raise exc
            try:
                value = exp.resolve(*args, **kwargs)
            except BaseException as exc:
                ledger.record(name, args, kwargs, exception=exc)
                raise
            ledger.record(name, args, kwargs, return_value=value)
            return value

        return _invoke

    def verify(self) -> None:
        """Verify all registered expectation call-count bounds against the ledger."""
        ledger: CallLedger = object.__getattribute__(self, "_ledger")
        expectations: dict[str, Expectation] = object.__getattribute__(self, "_expectations")
        failures: list[str] = []
        for method, exp in expectations.items():
            actual = ledger.count(method)
            if actual < exp.min_calls:
                failures.append(
                    f"{method}: expected >= {exp.min_calls} calls, got {actual}"
                )
            if exp.max_calls is not None and actual > exp.max_calls:
                failures.append(
                    f"{method}: expected <= {exp.max_calls} calls, got {actual}"
                )
        if failures:
            raise VerificationError("Mock verification failed: " + "; ".join(failures))
