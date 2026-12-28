"""Retry policies, backoff calculation, circuit breaker, and rate limiting."""

from __future__ import annotations

import functools
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, ParamSpec, TypeVar

from aite.core.exceptions import (
    CircuitOpenError,
    RateLimitExceededError,
    RetryExhaustedError,
    is_retryable,
)

P = ParamSpec("P")
R = TypeVar("R")


class BackoffStrategy(str, Enum):
    """Delay growth strategy between retry attempts."""

    CONSTANT = "constant"
    LINEAR = "linear"
    EXPONENTIAL = "exponential"


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Configuration controlling retry attempts and backoff timing."""

    max_attempts: int = 3
    base_delay: float = 0.2
    max_delay: float = 10.0
    multiplier: float = 2.0
    jitter: float = 0.1
    strategy: BackoffStrategy = BackoffStrategy.EXPONENTIAL
    retry_if: Callable[[BaseException], bool] = is_retryable

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay < 0:
            raise ValueError("base_delay must be >= 0")
        if self.max_delay < self.base_delay:
            raise ValueError("max_delay must be >= base_delay")
        if not 0.0 <= self.jitter <= 1.0:
            raise ValueError("jitter must be within [0.0, 1.0]")

    def delay_for_attempt(self, attempt: int, *, rng: random.Random | None = None) -> float:
        """Compute delay in seconds before retry following 1-based ``attempt``."""
        idx = max(0, attempt - 1)
        if self.strategy is BackoffStrategy.CONSTANT:
            delay = self.base_delay
        elif self.strategy is BackoffStrategy.LINEAR:
            delay = self.base_delay * (idx + 1)
        else:
            delay = self.base_delay * (self.multiplier**idx)

        delay = min(delay, self.max_delay)
        if self.jitter > 0 and delay > 0:
            generator = rng if rng is not None else random
            spread = delay * self.jitter
            delay = max(0.0, delay + generator.uniform(-spread, spread))
        return delay


def retry_call(
    func: Callable[[], R],
    policy: RetryPolicy | None = None,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, BaseException, float], None] | None = None,
) -> R:
    """Execute ``func`` under ``policy``, raising ``RetryExhaustedError`` on failure."""
    active_policy = policy or RetryPolicy()
    last_exc: BaseException | None = None

    for attempt in range(1, active_policy.max_attempts + 1):
        try:
            return func()
        except BaseException as exc:
            last_exc = exc
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            should_retry = attempt < active_policy.max_attempts and active_policy.retry_if(exc)
            if not should_retry:
                if attempt >= active_policy.max_attempts and active_policy.retry_if(exc):
                    raise RetryExhaustedError(
                        f"Operation failed after {attempt} attempts",
                        context={"attempts": attempt},
                        cause=exc,
                    ) from exc
                raise
            delay = active_policy.delay_for_attempt(attempt)
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            if delay > 0:
                sleep_fn(delay)

    raise RetryExhaustedError(
        "Operation exhausted retries without returning",
        context={"attempts": active_policy.max_attempts},
        cause=last_exc,
    )


def retry(
    policy: RetryPolicy | None = None,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator wrapping a callable with :func:`retry_call`."""
    active = policy or RetryPolicy()

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return retry_call(lambda: func(*args, **kwargs), active, sleep_fn=sleep_fn)

        return wrapper

    return decorator


class CircuitState(str, Enum):
    """Finite state machine states for :class:`CircuitBreaker`."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True, slots=True)
class CircuitBreakerConfig:
    """Thresholds controlling circuit-breaker state transitions."""

    failure_threshold: int = 5
    recovery_timeout: float = 30.0
    half_open_successes: int = 2

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if self.recovery_timeout <= 0:
            raise ValueError("recovery_timeout must be > 0")
        if self.half_open_successes < 1:
            raise ValueError("half_open_successes must be >= 1")


class CircuitBreaker:
    """Thread-safe circuit breaker guarding flaky external or subprocess calls."""

    def __init__(
        self,
        name: str,
        config: CircuitBreakerConfig | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._clock = clock
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> CircuitState:
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state

    def _maybe_transition_to_half_open(self) -> None:
        if self._state is CircuitState.OPEN and self._opened_at is not None:
            if self._clock() - self._opened_at >= self.config.recovery_timeout:
                self._state = CircuitState.HALF_OPEN
                self._success_count = 0

    def allow_request(self) -> bool:
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state is not CircuitState.OPEN

    def record_success(self) -> None:
        with self._lock:
            if self._state is CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.config.half_open_successes:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._success_count = 0
                    self._opened_at = None
            elif self._state is CircuitState.CLOSED:
                self._failure_count = 0

    def record_failure(self) -> None:
        with self._lock:
            if self._state is CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                self._success_count = 0
            else:
                self._failure_count += 1
                if self._failure_count >= self.config.failure_threshold:
                    self._state = CircuitState.OPEN
                    self._opened_at = self._clock()

    def reset(self) -> None:
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._success_count = 0
            self._opened_at = None

    def call(self, func: Callable[[], R]) -> R:
        if not self.allow_request():
            raise CircuitOpenError(
                f"Circuit breaker {self.name!r} is open",
                context={"breaker": self.name, "recovery_timeout": self.config.recovery_timeout},
            )
        try:
            result = func()
        except BaseException:
            self.record_failure()
            raise
        self.record_success()
        return result

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._maybe_transition_to_half_open()
            return {
                "name": self.name,
                "state": self._state.value,
                "failure_count": self._failure_count,
                "success_count": self._success_count,
            }


class TokenBucketLimiter:
    """Thread-safe token-bucket rate limiter."""

    def __init__(
        self,
        rate_per_second: float,
        capacity: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be > 0")
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.rate_per_second = rate_per_second
        self.capacity = float(capacity)
        self._tokens = float(capacity)
        self._clock = clock
        self._sleep = sleep_fn
        self._last_refill = clock()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last_refill)
        if elapsed > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate_per_second)
            self._last_refill = now

    def try_acquire(self, tokens: float = 1.0) -> bool:
        with self._lock:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def acquire(self, tokens: float = 1.0, *, timeout: float | None = None) -> None:
        if tokens > self.capacity:
            raise ValueError(f"Requested {tokens} tokens exceeds capacity {self.capacity}")
        deadline = self._clock() + timeout if timeout is not None else None
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                wait_time = (tokens - self._tokens) / self.rate_per_second
            if deadline is not None:
                remaining = deadline - self._clock()
                if remaining <= 0 or wait_time > remaining:
                    raise RateLimitExceededError(
                        "Token bucket rate limit exceeded",
                        context={"requested": tokens, "timeout": timeout},
                    )
                wait_time = min(wait_time, remaining)
            self._sleep(wait_time)


__all__ = [
    "BackoffStrategy",
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitState",
    "RetryPolicy",
    "TokenBucketLimiter",
    "retry",
    "retry_call",
]
