"""Thread and process parallel worker pool with deterministic ordering."""

from __future__ import annotations

import os
import time
from concurrent.futures import (
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    as_completed,
)
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence

from aite.execution.base import (
    ExecutionEvent,
    ExecutionHook,
    ExecutionStatus,
    SuiteSummary,
    TestCaseSpec,
    TestResult,
    TestRunner,
)


class PoolMode(str, Enum):
    """Concurrency backend used by :class:`ParallelWorkerPool`."""

    THREADS = "threads"
    PROCESSES = "processes"


@dataclass(frozen=True, slots=True)
class WorkerPoolConfig:
    """Configuration for parallel test suite execution."""

    max_workers: int | None = None
    mode: PoolMode = PoolMode.THREADS
    serial_tags: frozenset[str] = frozenset({"serial", "exclusive"})
    fail_fast: bool = False
    preserve_order: bool = True

    def resolved_workers(self) -> int:
        """Resolve effective worker count with a sensible CPU fallback."""
        if self.max_workers is not None:
            if self.max_workers < 1:
                raise ValueError("max_workers must be >= 1")
            return self.max_workers
        return max(1, os.cpu_count() or 1)


def _run_in_worker(
    runner_factory: Callable[[], TestRunner],
    spec: TestCaseSpec,
) -> TestResult:
    """Top-level helper suitable for pickling in process pool mode."""
    runner = runner_factory()
    return runner.run_test(spec)


class ParallelWorkerPool:
    """Executes test specifications across threads or worker processes.

    Specs carrying any tag in ``config.serial_tags`` are deferred to a serial
    phase after parallel work completes so exclusive resources remain safe.
    """

    def __init__(
        self,
        runner: TestRunner | None = None,
        runner_factory: Callable[[], TestRunner] | None = None,
        config: WorkerPoolConfig | None = None,
        hooks: Sequence[ExecutionHook] = (),
    ) -> None:
        self._config = config or WorkerPoolConfig()
        self._runner = runner
        self._runner_factory = runner_factory
        self._hooks = list(hooks)

        if self._config.mode == PoolMode.PROCESSES and self._runner_factory is None:
            raise ValueError("runner_factory is required when mode is PoolMode.PROCESSES")
        if self._config.mode == PoolMode.THREADS and self._runner is None and self._runner_factory is None:
            raise ValueError("Provide either runner or runner_factory")

    @property
    def config(self) -> WorkerPoolConfig:
        return self._config

    def _emit(self, event: ExecutionEvent) -> None:
        for hook in self._hooks:
            hook.on_event(event)

    def _get_thread_runner(self) -> TestRunner:
        if self._runner is not None:
            return self._runner
        assert self._runner_factory is not None
        return self._runner_factory()

    def _safe_run(self, spec: TestCaseSpec) -> TestResult:
        runner = self._get_thread_runner()
        start = time.perf_counter()
        try:
            return runner.run_test(spec)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.ERROR,
                duration_ms=elapsed_ms,
                error_message=f"Worker exception: {type(exc).__name__}: {exc}",
            )

    def _partition_specs(
        self,
        specs: Sequence[TestCaseSpec],
    ) -> tuple[list[tuple[int, TestCaseSpec]], list[tuple[int, TestCaseSpec]]]:
        parallel: list[tuple[int, TestCaseSpec]] = []
        serial: list[tuple[int, TestCaseSpec]] = []
        for idx, spec in enumerate(specs):
            if spec.tags & self._config.serial_tags:
                serial.append((idx, spec))
            else:
                parallel.append((idx, spec))
        return parallel, serial

    def _run_parallel_batch(
        self,
        batch: Sequence[tuple[int, TestCaseSpec]],
        workers: int,
    ) -> tuple[dict[int, TestResult], bool]:
        indexed_results: dict[int, TestResult] = {}
        aborted = False
        if not batch:
            return indexed_results, aborted

        executor_cls = (
            ThreadPoolExecutor if self._config.mode == PoolMode.THREADS else ProcessPoolExecutor
        )
        with executor_cls(max_workers=workers) as executor:
            future_map: dict[Future[TestResult], tuple[int, TestCaseSpec]] = {}
            for idx, spec in batch:
                self._emit(ExecutionEvent(phase="test_start", node_id=spec.node_id))
                if self._config.mode == PoolMode.THREADS:
                    fut = executor.submit(self._safe_run, spec)
                else:
                    assert self._runner_factory is not None
                    fut = executor.submit(_run_in_worker, self._runner_factory, spec)
                future_map[fut] = (idx, spec)

            for fut in as_completed(future_map):
                idx, spec = future_map[fut]
                try:
                    result = fut.result()
                except Exception as exc:
                    result = TestResult(
                        node_id=spec.node_id,
                        status=ExecutionStatus.ERROR,
                        duration_ms=0.0,
                        error_message=f"Future failed: {type(exc).__name__}: {exc}",
                    )
                indexed_results[idx] = result
                self._emit(
                    ExecutionEvent(
                        phase="test_end",
                        node_id=spec.node_id,
                        result=result,
                    )
                )
                if self._config.fail_fast and result.status.is_failure:
                    aborted = True
                    for pending in future_map:
                        pending.cancel()
                    break

        return indexed_results, aborted

    def run_suite(self, specs: Iterable[TestCaseSpec]) -> SuiteSummary:
        """Run all specs using parallel workers followed by serial specs."""
        spec_list = list(specs)
        suite_start = time.perf_counter()
        self._emit(ExecutionEvent(phase="suite_start"))

        parallel_batch, serial_batch = self._partition_specs(spec_list)
        workers = self._config.resolved_workers()
        indexed_results, aborted = self._run_parallel_batch(parallel_batch, workers)

        if not aborted:
            for idx, spec in serial_batch:
                self._emit(ExecutionEvent(phase="test_start", node_id=spec.node_id))
                result = self._safe_run(spec)
                indexed_results[idx] = result
                self._emit(
                    ExecutionEvent(
                        phase="test_end",
                        node_id=spec.node_id,
                        result=result,
                    )
                )
                if self._config.fail_fast and result.status.is_failure:
                    break

        if self._config.preserve_order:
            ordered = tuple(indexed_results[i] for i in sorted(indexed_results))
        else:
            ordered = tuple(indexed_results.values())

        total_ms = (time.perf_counter() - suite_start) * 1000.0
        self._emit(ExecutionEvent(phase="suite_end"))
        return SuiteSummary(results=ordered, total_duration_ms=total_ms)
