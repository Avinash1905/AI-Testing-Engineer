"""LRU/TTL in-memory cache, content-addressed disk cache, and hashing helpers."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeVar

from aite.core.exceptions import CacheError

K = TypeVar("K")
V = TypeVar("V")


def content_hash(data: str | bytes, *, algorithm: str = "sha256", length: int | None = None) -> str:
    """Compute a deterministic hex digest for text or raw bytes."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    digest = hashlib.new(algorithm, raw).hexdigest()
    return digest[:length] if length is not None else digest


def file_hash(path: Path, *, algorithm: str = "sha256", chunk_size: int = 65_536) -> str:
    """Stream-hash a file from disk without loading it completely into memory."""
    hasher = hashlib.new(algorithm)
    with Path(path).open("rb") as fh:
        while chunk := fh.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def fingerprint_value(value: Any, *, length: int = 32) -> str:
    """Compute a stable SHA-256 fingerprint for JSON-serializable values."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=repr)
    return content_hash(canonical, length=length)


@dataclass(frozen=True, slots=True)
class CacheStats:
    """Hit/miss/eviction telemetry for a cache instance."""

    hits: int
    misses: int
    evictions: int
    expirations: int
    size: int
    max_entries: int

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0


@dataclass(slots=True)
class _CacheEntry(Generic[V]):
    value: V
    expires_at: float | None


class LRUTTLCache(Generic[K, V]):
    """Thread-safe bounded LRU cache with per-entry TTL expiration."""

    def __init__(
        self,
        max_entries: int = 1024,
        default_ttl: float | None = 3600.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if default_ttl is not None and default_ttl <= 0:
            raise ValueError("default_ttl must be > 0 or None")
        self.max_entries = max_entries
        self.default_ttl = default_ttl
        self._clock = clock
        self._lock = threading.RLock()
        self._store: OrderedDict[K, _CacheEntry[V]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0

    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return default
            if self._is_expired(entry):
                del self._store[key]
                self._expirations += 1
                self._misses += 1
                return default
            self._store.move_to_end(key)
            self._hits += 1
            return entry.value

    def set(self, key: K, value: V, *, ttl: float | None = None) -> None:
        effective_ttl = self.default_ttl if ttl is None else ttl
        if effective_ttl is not None and effective_ttl <= 0:
            raise ValueError("ttl must be > 0")
        expires_at = self._clock() + effective_ttl if effective_ttl is not None else None
        with self._lock:
            self._store[key] = _CacheEntry(value=value, expires_at=expires_at)
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)
                self._evictions += 1

    def get_or_compute(
        self,
        key: K,
        factory: Callable[[], V],
        *,
        ttl: float | None = None,
    ) -> V:
        sentinel = object()
        cached = self.get(key, default=sentinel)  # type: ignore[arg-type]
        if cached is not sentinel:
            return cached  # type: ignore[return-value]
        value = factory()
        self.set(key, value, ttl=ttl)
        return value

    def delete(self, key: K) -> bool:
        with self._lock:
            return self._store.pop(key, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def prune_expired(self) -> int:
        with self._lock:
            expired_keys = [k for k, entry in self._store.items() if self._is_expired(entry)]
            for key in expired_keys:
                del self._store[key]
            self._expirations += len(expired_keys)
            return len(expired_keys)

    def stats(self) -> CacheStats:
        with self._lock:
            return CacheStats(
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                expirations=self._expirations,
                size=len(self._store),
                max_entries=self.max_entries,
            )

    def _is_expired(self, entry: _CacheEntry[V]) -> bool:
        return entry.expires_at is not None and self._clock() >= entry.expires_at

    def __contains__(self, key: object) -> bool:
        with self._lock:
            entry = self._store.get(key)  # type: ignore[arg-type]
            if entry is None:
                return False
            if self._is_expired(entry):
                del self._store[key]  # type: ignore[arg-type]
                self._expirations += 1
                return False
            return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)


class DiskCache:
    """Content-addressed JSON disk cache with optional TTL validation."""

    def __init__(self, directory: Path, *, default_ttl: float | None = 86_400.0) -> None:
        self.directory = Path(directory)
        self.default_ttl = default_ttl
        self._lock = threading.Lock()

    def _entry_path(self, key: str) -> Path:
        digest = content_hash(key)
        return self.directory / digest[:2] / f"{digest}.json"

    def get(self, key: str, default: Any = None) -> Any:
        path = self._entry_path(key)
        if not path.is_file():
            return default
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CacheError(
                f"Failed to read cache entry for key {key!r}",
                context={"path": str(path)},
                cause=exc,
            ) from exc
        expires_at = payload.get("expires_at")
        if expires_at is not None and time.time() >= float(expires_at):
            self.delete(key)
            return default
        return payload.get("value", default)

    def set(self, key: str, value: Any, *, ttl: float | None = None) -> Path:
        effective_ttl = self.default_ttl if ttl is None else ttl
        expires_at = time.time() + effective_ttl if effective_ttl is not None else None
        payload = {"key": key, "expires_at": expires_at, "value": value}
        path = self._entry_path(key)
        tmp_path = path.with_suffix(".json.tmp")
        try:
            with self._lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                tmp_path.replace(path)
        except (OSError, TypeError) as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise CacheError(
                f"Failed to write cache entry for key {key!r}",
                context={"path": str(path)},
                cause=exc,
            ) from exc
        return path

    def delete(self, key: str) -> bool:
        path = self._entry_path(key)
        with self._lock:
            if path.is_file():
                path.unlink()
                return True
            return False

    def clear(self) -> int:
        removed = 0
        if not self.directory.exists():
            return 0
        with self._lock:
            for item in self.directory.rglob("*.json"):
                item.unlink(missing_ok=True)
                removed += 1
        return removed


__all__ = [
    "CacheStats",
    "DiskCache",
    "LRUTTLCache",
    "content_hash",
    "file_hash",
    "fingerprint_value",
]
