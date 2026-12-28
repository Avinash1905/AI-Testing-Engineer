"""In-process telemetry metrics and hierarchical tracing spans."""

from __future__ import annotations

import contextvars
import json
import math
import threading
import time
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

_active_span: contextvars.ContextVar[Span | None] = contextvars.ContextVar(
    "aite_active_span", default=None
)

DEFAULT_HISTOGRAM_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)


def _label_key(labels: Mapping[str, str] | None) -> tuple[tuple[str, str], ...]:
    if not labels:
        return ()
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))


class Counter:
    """Thread-safe monotonically increasing counter metric."""

    def __init__(self, name: str, description: str = "") -> None:
        self.name = name
        self.description = description
        self._lock = threading.Lock()
        self._values: dict[tuple[tuple[str, str], ...], float] = {}

    def inc(self, amount: float = 1.0, *, labels: Mapping[str, str] | None = None) -> float:
        if amount < 0:
            raise ValueError("Counter increment must be non-negative")
        key = _label_key(labels)
        with self._lock:
            new_val = self._values.get(key, 0.0) + amount
            self._values[key] = new_val
            return new_val

    def get(self, *, labels: Mapping[str, str] | None = None) -> float:
        key = _label_key(labels)
        with self._lock:
            return self._values.get(key, 0.0)

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"name": self.name, "type": "counter", "labels": dict(k), "value": v}
                for k, v in self._values.items()
            ]


class Gauge:
    """Thread-safe gauge metric supporting arbitrary point-in-time values."""

    def __init__(self, name: str, description: str = "") -> None:
        self.name = name
        self.description = description
        self._lock = threading.Lock()
        self._values: dict[tuple[tuple[str, str], ...], float] = {}

    def set(self, value: float, *, labels: Mapping[str, str] | None = None) -> None:
        key = _label_key(labels)
        with self._lock:
            self._values[key] = value

    def add(self, delta: float, *, labels: Mapping[str, str] | None = None) -> float:
        key = _label_key(labels)
        with self._lock:
            new_val = self._values.get(key, 0.0) + delta
            self._values[key] = new_val
            return new_val

    def get(self, *, labels: Mapping[str, str] | None = None) -> float:
        key = _label_key(labels)
        with self._lock:
            return self._values.get(key, 0.0)

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"name": self.name, "type": "gauge", "labels": dict(k), "value": v}
                for k, v in self._values.items()
            ]


@dataclass(slots=True)
class _HistogramState:
    counts: list[int]
    total: float = 0.0
    samples: int = 0
    minimum: float = math.inf
    maximum: float = -math.inf


class Histogram:
    """Thread-safe bucketed histogram recording count, sum, min, and max."""

    def __init__(
        self,
        name: str,
        description: str = "",
        *,
        buckets: Sequence[float] = DEFAULT_HISTOGRAM_BUCKETS,
    ) -> None:
        self.name = name
        self.description = description
        self.buckets: tuple[float, ...] = tuple(sorted(buckets))
        self._lock = threading.Lock()
        self._states: dict[tuple[tuple[str, str], ...], _HistogramState] = {}

    def observe(self, value: float, *, labels: Mapping[str, str] | None = None) -> None:
        key = _label_key(labels)
        with self._lock:
            state = self._states.get(key)
            if state is None:
                state = _HistogramState(counts=[0] * (len(self.buckets) + 1))
                self._states[key] = state
            state.total += value
            state.samples += 1
            if value < state.minimum:
                state.minimum = value
            if value > state.maximum:
                state.maximum = value
            placed = False
            for idx, upper in enumerate(self.buckets):
                if value <= upper:
                    state.counts[idx] += 1
                    placed = True
                    break
            if not placed:
                state.counts[-1] += 1

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            output: list[dict[str, Any]] = []
            for key, state in self._states.items():
                bucket_map = {
                    str(upper): count for upper, count in zip(self.buckets, state.counts[:-1])
                }
                bucket_map["+Inf"] = state.counts[-1]
                output.append(
                    {
                        "name": self.name,
                        "type": "histogram",
                        "labels": dict(key),
                        "count": state.samples,
                        "sum": state.total,
                        "min": None if state.samples == 0 else state.minimum,
                        "max": None if state.samples == 0 else state.maximum,
                        "buckets": bucket_map,
                    }
                )
            return output


class MetricsRegistry:
    """Central registry managing named counters, gauges, and histograms."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, Counter] = {}
        self._gauges: dict[str, Gauge] = {}
        self._histograms: dict[str, Histogram] = {}

    def counter(self, name: str, description: str = "") -> Counter:
        with self._lock:
            if name not in self._counters:
                self._counters[name] = Counter(name, description)
            return self._counters[name]

    def gauge(self, name: str, description: str = "") -> Gauge:
        with self._lock:
            if name not in self._gauges:
                self._gauges[name] = Gauge(name, description)
            return self._gauges[name]

    def histogram(
        self,
        name: str,
        description: str = "",
        *,
        buckets: Sequence[float] = DEFAULT_HISTOGRAM_BUCKETS,
    ) -> Histogram:
        with self._lock:
            if name not in self._histograms:
                self._histograms[name] = Histogram(name, description, buckets=buckets)
            return self._histograms[name]

    def snapshot(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        with self._lock:
            metrics = list(self._counters.values()) + list(self._gauges.values()) + list(
                self._histograms.values()
            )
        for metric in metrics:
            items.extend(metric.snapshot())
        return items


@dataclass(slots=True)
class Span:
    """Single timed tracing span with attributes, events, and status."""

    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    start_ns: int = field(default_factory=time.time_ns)
    end_ns: int | None = None
    status: str = "ok"
    error: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    def add_event(self, name: str, **attributes: Any) -> None:
        self.events.append({"name": name, "timestamp_ns": time.time_ns(), "attributes": attributes})

    def record_exception(self, exc: BaseException) -> None:
        self.status = "error"
        self.error = f"{type(exc).__name__}: {exc}"
        self.add_event("exception", type=type(exc).__name__, message=str(exc))

    def finish(self) -> None:
        if self.end_ns is None:
            self.end_ns = time.time_ns()

    @property
    def duration_ms(self) -> float:
        end = self.end_ns if self.end_ns is not None else time.time_ns()
        return max(0.0, (end - self.start_ns) / 1_000_000.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "start_ns": self.start_ns,
            "end_ns": self.end_ns,
            "duration_ms": round(self.duration_ms, 3),
            "status": self.status,
            "error": self.error,
            "attributes": dict(self.attributes),
            "events": list(self.events),
        }


class SpanExporter(Protocol):
    """Protocol implemented by span export backends."""

    def export(self, span: Span) -> None: ...


class InMemoryExporter:
    """Thread-safe exporter storing finished spans in memory for tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spans: list[Span] = []

    def export(self, span: Span) -> None:
        with self._lock:
            self._spans.append(span)

    @property
    def spans(self) -> list[Span]:
        with self._lock:
            return list(self._spans)

    def clear(self) -> None:
        with self._lock:
            self._spans.clear()


class JSONLineExporter:
    """Append finished spans as JSON-Lines records to a file path."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()

    def export(self, span: Span) -> None:
        line = json.dumps(span.to_dict(), default=str, ensure_ascii=False)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(f"{line}\n")


class Tracer:
    """Hierarchical span tracer storing parent-child links in ``contextvars``."""

    def __init__(
        self,
        service_name: str = "aite",
        exporters: Sequence[SpanExporter] = (),
    ) -> None:
        self.service_name = service_name
        self._exporters: list[SpanExporter] = list(exporters)

    def add_exporter(self, exporter: SpanExporter) -> None:
        self._exporters.append(exporter)

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[Span]:
        parent = _active_span.get()
        trace_id = parent.trace_id if parent is not None else uuid.uuid4().hex
        span = Span(
            name=name,
            trace_id=trace_id,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=parent.span_id if parent is not None else None,
            attributes={"service": self.service_name, **attributes},
        )
        token = _active_span.set(span)
        try:
            yield span
        except BaseException as exc:
            span.record_exception(exc)
            raise
        finally:
            span.finish()
            _active_span.reset(token)
            for exporter in self._exporters:
                exporter.export(span)

    @staticmethod
    def current_span() -> Span | None:
        return _active_span.get()


__all__ = [
    "DEFAULT_HISTOGRAM_BUCKETS",
    "Counter",
    "Gauge",
    "Histogram",
    "InMemoryExporter",
    "JSONLineExporter",
    "MetricsRegistry",
    "Span",
    "SpanExporter",
    "Tracer",
]
