"""Smart retry policy with transient failure classification and retry budgets."""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass, field, replace
from typing import Callable, Pattern

from aite.execution.base import ExecutionStatus, TestCaseSpec, TestResult, TestRunner

DEFAULT_TRANSIENT_PATTERNS: tuple[str, ...] = (
    r"connection\s+reset",
    r"connection\s+refused",
    r"temporarily\s+unavailable",
    r"timed?\s*out",
    r"\b(429|502|503|504)\b",
    r"deadlock\s+detected",
    r"database\s+is\s+locked",
    r"broken\s+pipe",
    r"network\s+is\s+unreachable",
)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Configuration controlling retry eligibility and backoff timing."""

    max_attempts: int = 3
    base_delay_seconds: float = 0.25
    backoff_multiplier: float = 2.0
    max_delay_seconds: float = 5.0
    jitter_fraction: float = 0.2
    retry_statuses: frozenset[ExecutionStatus] = frozenset(
        {ExecutionStatus.FAILED, ExecutionStatus.ERROR, ExecutionStatus.TIMEOUT}
    )
    transient_patterns: tuple[str, ...] = DEFAULT_TRANSIENT_PATTERNS
    retry_all_failures: bool = False

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_seconds < 0:
            raise ValueError("base_delay_seconds cannot be negative")
        if self.backoff_multiplier < 1.0:
            raise ValueError("backoff_multiplier must be >= 1.0")
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("max_delay_seconds must be >= base_delay_seconds")
        if not 0.0 <= self.jitter_fraction <= 1.0:
            raise ValueError("jitter_fraction must be in [0.0, 1.0]")

    def compiled_patterns(self) -> tuple[Pattern[str], ...]:
        """Compile transient error regexes using case-insensitive matching."""
        return tuple(re.compile(p, re.IGNORECASE) for p in self.transient_patterns)

    def compute_delay(self, attempt: int, rng: random.Random | None = None) -> float:
        """Compute bounded exponential backoff delay before the next retry."""
        if attempt < 1:
            raise ValueError("attempt must be >= 1")
        raw = self.base_delay_seconds * (self.backoff_multiplier ** (attempt - 1))
        capped = min(self.max_delay_seconds, raw)
        if self.jitter_fraction == 0.0 or capped == 0.0:
            return capped
        generator = rng or random
        spread = capped * self.jitter_fraction
        return max(0.0, capped + generator.uniform(-spread, spread))


def is_transient_failure(
    result: TestResult,
    patterns: tuple[Pattern[str], ...],
) -> bool:
    """Return True if ``result`` matches known transient error signatures."""
    if result.status == ExecutionStatus.TIMEOUT:
        return True
    haystack = "\n".join(filter(None, (result.error_message, result.stderr, result.stdout)))
    return any(pattern.search(haystack) for pattern in patterns)


class RetryBudget:
    """Caps total retries across an entire test suite to prevent retry storms."""

    def __init__(self, max_total_retries: int) -> None:
        if max_total_retries < 0:
            raise ValueError("max_total_retries cannot be negative")
        self._max_total = max_total_retries
        self._used = 0

    @property
    def remaining(self) -> int:
        return max(0, self._max_total - self._used)

    @property
    def used(self) -> int:
        return self._used

    def consume(self) -> bool:
        """Attempt to claim one retry token; return False when exhausted."""
        if self._used >= self._max_total:
            return False
        self._used += 1
        return True

    def reset(self) -> None:
        """Restore budget usage back to zero."""
        self._used = 0


@dataclass(frozen=True, slots=True)
class RetryOutcome:
    """Full audit record of all attempts executed for a single test."""

    final_result: TestResult
    attempts: tuple[TestResult, ...]
    recovered: bool
    total_delay_seconds: float = 0.0

    @property
    def attempt_count(self) -> int:
        return len(self.attempts)


class RetryingTestRunner:
    """Decorator runner applying :class:`RetryPolicy` with optional budget caps."""

    def __init__(
        self,
        inner: TestRunner,
        policy: RetryPolicy | None = None,
        budget: RetryBudget | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        seed: int | None = None,
    ) -> None:
        self._inner = inner
        self._policy = policy or RetryPolicy()
        self._budget = budget
        self._sleep = sleep_fn
        self._rng = random.Random(seed)
        self._patterns = self._policy.compiled_patterns()
        self._outcomes: dict[str, RetryOutcome] = {}

    @property
    def policy(self) -> RetryPolicy:
        return self._policy

    @property
    def outcomes(self) -> dict[str, RetryOutcome]:
        return dict(self._outcomes)

    def _should_retry(self, result: TestResult, attempt: int) -> bool:
        if attempt >= self._policy.max_attempts:
            return False
        if result.status not in self._policy.retry_statuses:
            return False
        if not self._policy.retry_all_failures and not is_transient_failure(result, self._patterns):
            return False
        if self._budget is not None and not self._budget.consume():
            return False
        return True

    def run_with_audit(self, spec: TestCaseSpec) -> RetryOutcome:
        """Execute ``spec`` with retries and return the complete :class:`RetryOutcome`."""
        attempts: list[TestResult] = []
        total_delay = 0.0

        for attempt in range(1, self._policy.max_attempts + 1):
            raw = self._inner.run_test(spec)
            stamped = replace(raw, attempt=attempt)
            attempts.append(stamped)

            if not self._should_retry(stamped, attempt):
                break

            delay = self._policy.compute_delay(attempt, rng=self._rng)
            total_delay += delay
            if delay > 0:
                self._sleep(delay)

        final = attempts[-1]
        recovered = len(attempts) > 1 and final.passed
        meta = dict(final.metadata)
        meta["retry_attempts"] = len(attempts)
        meta["retry_recovered"] = recovered
        meta["retry_delay_seconds"] = round(total_delay, 4)
        final_with_meta = replace(final, metadata=meta)

        outcome = RetryOutcome(
            final_result=final_with_meta,
            attempts=tuple(attempts),
            recovered=recovered,
            total_delay_seconds=total_delay,
        )
        self._outcomes[spec.node_id] = outcome
        return outcome

    def run_test(self, spec: TestCaseSpec) -> TestResult:
        """Execute ``spec`` through the retry loop and return the final result."""
        return self.run_with_audit(spec).final_result

    def recovered_tests(self) -> list[str]:
        """Return node IDs that failed initially but passed on a subsequent retry."""
        return sorted(nid for nid, outcome in self._outcomes.items() if outcome.recovered)
