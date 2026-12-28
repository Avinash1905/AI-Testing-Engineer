"""Generic plugin registry and lightweight dependency injection container."""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Generic, TypeVar, get_type_hints

from aite.core.exceptions import (
    DependencyResolutionError,
    DuplicatePluginError,
    PluginNotFoundError,
)

T = TypeVar("T")


class Lifetime(str, Enum):
    """Service instantiation lifetime managed by :class:`Container`."""

    SINGLETON = "singleton"
    TRANSIENT = "transient"
    SCOPED = "scoped"


@dataclass(frozen=True, slots=True)
class PluginSpec(Generic[T]):
    """Metadata describing a registered plugin entry."""

    name: str
    factory: Callable[..., T]
    version: str = "0.1.0"
    priority: int = 100
    tags: frozenset[str] = field(default_factory=frozenset)
    description: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Plugin name must not be empty")
        object.__setattr__(self, "tags", frozenset(self.tags))
        object.__setattr__(self, "metadata", dict(self.metadata))


class PluginRegistry(Generic[T]):
    """Thread-safe registry storing named plugins ordered by priority."""

    def __init__(self, namespace: str) -> None:
        self.namespace = namespace
        self._lock = threading.RLock()
        self._entries: dict[str, PluginSpec[T]] = {}

    def register(
        self,
        name: str,
        factory: Callable[..., T],
        *,
        version: str = "0.1.0",
        priority: int = 100,
        tags: Iterable[str] = (),
        description: str = "",
        metadata: Mapping[str, Any] | None = None,
        replace: bool = False,
    ) -> PluginSpec[T]:
        with self._lock:
            if name in self._entries and not replace:
                raise DuplicatePluginError(
                    f"Plugin {name!r} is already registered in {self.namespace!r}",
                    context={"namespace": self.namespace, "plugin": name},
                )
            spec = PluginSpec(
                name=name,
                factory=factory,
                version=version,
                priority=priority,
                tags=frozenset(tags),
                description=description,
                metadata=metadata or {},
            )
            self._entries[name] = spec
            return spec

    def plugin(
        self,
        name: str,
        *,
        version: str = "0.1.0",
        priority: int = 100,
        tags: Iterable[str] = (),
        description: str = "",
        replace: bool = False,
    ) -> Callable[[Callable[..., T]], Callable[..., T]]:
        """Decorator registering a class or factory function under ``name``."""

        def decorator(target: Callable[..., T]) -> Callable[..., T]:
            self.register(
                name,
                target,
                version=version,
                priority=priority,
                tags=tags,
                description=description,
                replace=replace,
            )
            return target

        return decorator

    def unregister(self, name: str) -> PluginSpec[T]:
        with self._lock:
            if name not in self._entries:
                raise PluginNotFoundError(
                    f"Plugin {name!r} is not registered in {self.namespace!r}",
                    context={"namespace": self.namespace, "plugin": name},
                )
            return self._entries.pop(name)

    def get_spec(self, name: str) -> PluginSpec[T]:
        with self._lock:
            spec = self._entries.get(name)
            if spec is None:
                raise PluginNotFoundError(
                    f"Plugin {name!r} not found in {self.namespace!r}",
                    context={
                        "namespace": self.namespace,
                        "plugin": name,
                        "available": sorted(self._entries),
                    },
                )
            return spec

    def create(self, name: str, /, *args: Any, **kwargs: Any) -> T:
        return self.get_spec(name).factory(*args, **kwargs)

    def list_specs(self, *, tag: str | None = None) -> list[PluginSpec[T]]:
        with self._lock:
            items = list(self._entries.values())
        if tag is not None:
            items = [spec for spec in items if tag in spec.tags]
        return sorted(items, key=lambda s: (s.priority, s.name))

    def names(self) -> list[str]:
        return [spec.name for spec in self.list_specs()]

    def __contains__(self, name: object) -> bool:
        with self._lock:
            return name in self._entries

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


@dataclass(slots=True)
class _ServiceBinding:
    key: Any
    provider: Callable[[Container], Any]
    lifetime: Lifetime


class ServiceScope:
    """Isolated scope caching ``Lifetime.SCOPED`` instances for a unit of work."""

    def __init__(self, container: Container) -> None:
        self._container = container
        self._scoped_instances: dict[Any, Any] = {}
        self._lock = threading.RLock()

    def resolve(self, key: type[T] | str) -> T:
        return self._container._resolve_internal(key, scope=self, resolving=set())

    def close(self) -> None:
        with self._lock:
            instances = list(self._scoped_instances.values())
            self._scoped_instances.clear()
        for inst in reversed(instances):
            closer = getattr(inst, "close", None)
            if callable(closer):
                closer()

    def __enter__(self) -> ServiceScope:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class Container:
    """Lightweight DI container with cycle detection and constructor injection."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._bindings: dict[Any, _ServiceBinding] = {}
        self._singletons: dict[Any, Any] = {}

    def register_instance(self, key: Any, instance: Any) -> Container:
        with self._lock:
            self._bindings[key] = _ServiceBinding(
                key=key,
                provider=lambda _: instance,
                lifetime=Lifetime.SINGLETON,
            )
            self._singletons[key] = instance
        return self

    def register_factory(
        self,
        key: Any,
        factory: Callable[[Container], Any],
        *,
        lifetime: Lifetime = Lifetime.SINGLETON,
    ) -> Container:
        with self._lock:
            self._bindings[key] = _ServiceBinding(key=key, provider=factory, lifetime=lifetime)
            self._singletons.pop(key, None)
        return self

    def register_type(
        self,
        key: type[Any],
        implementation: type[Any] | None = None,
        *,
        lifetime: Lifetime = Lifetime.SINGLETON,
    ) -> Container:
        target = implementation if implementation is not None else key

        def provider(container: Container) -> Any:
            return container._instantiate_type(target)

        return self.register_factory(key, provider, lifetime=lifetime)

    def resolve(self, key: type[T] | str) -> T:
        return self._resolve_internal(key, scope=None, resolving=set())

    def is_registered(self, key: Any) -> bool:
        with self._lock:
            return key in self._bindings

    def create_scope(self) -> ServiceScope:
        return ServiceScope(self)

    def _resolve_internal(
        self,
        key: Any,
        *,
        scope: ServiceScope | None,
        resolving: set[Any],
    ) -> Any:
        with self._lock:
            binding = self._bindings.get(key)
            if binding is None:
                raise DependencyResolutionError(
                    f"No binding registered for dependency {key!r}",
                    context={"dependency": repr(key)},
                )
            if key in resolving:
                raise DependencyResolutionError(
                    f"Circular dependency detected while resolving {key!r}",
                    context={"dependency": repr(key)},
                )
            if binding.lifetime is Lifetime.SINGLETON and key in self._singletons:
                return self._singletons[key]

        if binding.lifetime is Lifetime.SCOPED:
            if scope is None:
                raise DependencyResolutionError(
                    f"Scoped dependency {key!r} cannot be resolved without an active ServiceScope",
                    context={"dependency": repr(key)},
                )
            with scope._lock:
                if key in scope._scoped_instances:
                    return scope._scoped_instances[key]

        resolving.add(key)
        try:
            instance = binding.provider(self)
        finally:
            resolving.discard(key)

        if binding.lifetime is Lifetime.SINGLETON:
            with self._lock:
                self._singletons[key] = instance
        elif binding.lifetime is Lifetime.SCOPED and scope is not None:
            with scope._lock:
                scope._scoped_instances[key] = instance
        return instance

    def _instantiate_type(self, cls: type[Any]) -> Any:
        sig = inspect.signature(cls.__init__)
        try:
            hints = get_type_hints(cls.__init__)
        except Exception:
            hints = {}

        kwargs: dict[str, Any] = {}
        for name, param in sig.parameters.items():
            if name == "self":
                continue
            if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue
            annotation = hints.get(name, param.annotation)
            if annotation is not inspect.Parameter.empty and self.is_registered(annotation):
                kwargs[name] = self.resolve(annotation)
            elif param.default is inspect.Parameter.empty:
                raise DependencyResolutionError(
                    f"Cannot inject parameter {name!r} of {cls.__name__}",
                    context={"class": cls.__name__, "parameter": name, "annotation": repr(annotation)},
                )
        return cls(**kwargs)


__all__ = [
    "Container",
    "Lifetime",
    "PluginRegistry",
    "PluginSpec",
    "ServiceScope",
]
