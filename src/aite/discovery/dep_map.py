"""Module dependency mapping, coupling metrics, and layer boundary checks."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aite.discovery.base import ImportRecord, RepositoryIndex


@dataclass(frozen=True, slots=True)
class LayerRule:
    """Architectural constraint forbidding ``source_prefix`` from importing ``forbidden_prefix``."""

    source_prefix: str
    forbidden_prefix: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class LayerViolation:
    """Observed import violating a configured :class:`LayerRule`."""

    source_module: str
    target_module: str
    rule: LayerRule


@dataclass(frozen=True, slots=True)
class ModuleMetrics:
    """Robert C. Martin afferent/efferent coupling metrics for a module."""

    module: str
    fan_in: int
    fan_out: int
    external_deps: int

    @property
    def instability(self) -> float:
        total = self.fan_in + self.fan_out
        return self.fan_out / total if total > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "fan_in": self.fan_in,
            "fan_out": self.fan_out,
            "external_deps": self.external_deps,
            "instability": round(self.instability, 4),
        }


def _file_to_module(path: str) -> str:
    clean = path.replace("\\", "/")
    if clean.startswith("src/"):
        clean = clean[4:]
    p = Path(clean)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else p.stem


@dataclass(slots=True)
class DependencyMap:
    """Directed internal/external dependency graph over repository modules."""

    modules: set[str] = field(default_factory=set)
    internal_edges: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    reverse_edges: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    external_edges: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def add_module(self, module: str) -> None:
        self.modules.add(module)

    def add_internal_dependency(self, source: str, target: str) -> None:
        if source == target:
            return
        self.modules.add(source)
        self.modules.add(target)
        self.internal_edges[source].add(target)
        self.reverse_edges[target].add(source)

    def add_external_dependency(self, source: str, package: str) -> None:
        self.modules.add(source)
        self.external_edges[source].add(package)

    def dependencies_of(self, module: str) -> set[str]:
        return set(self.internal_edges.get(module, ()))

    def dependents_of(self, module: str) -> set[str]:
        return set(self.reverse_edges.get(module, ()))

    def transitive_dependents(self, module: str) -> set[str]:
        """Return all modules directly or transitively affected if ``module`` changes."""
        visited: set[str] = set()
        queue: deque[str] = deque([module])
        while queue:
            current = queue.popleft()
            for dep in self.reverse_edges.get(current, ()):
                if dep != module and dep not in visited:
                    visited.add(dep)
                    queue.append(dep)
        return visited

    def metrics(self) -> dict[str, ModuleMetrics]:
        return {
            mod: ModuleMetrics(
                module=mod,
                fan_in=len(self.reverse_edges.get(mod, ())),
                fan_out=len(self.internal_edges.get(mod, ())),
                external_deps=len(self.external_edges.get(mod, ())),
            )
            for mod in sorted(self.modules)
        }

    def find_circular_dependencies(self) -> list[list[str]]:
        """Detect circular import components using Tarjan's SCC algorithm."""
        idx_counter = 0
        stack: list[str] = []
        on_stack: set[str] = set()
        indices: dict[str, int] = {}
        lowlinks: dict[str, int] = {}
        cycles: list[list[str]] = []

        def dfs(node: str) -> None:
            nonlocal idx_counter
            indices[node] = idx_counter
            lowlinks[node] = idx_counter
            idx_counter += 1
            stack.append(node)
            on_stack.add(node)

            for nxt in sorted(self.internal_edges.get(node, ())):
                if nxt not in indices:
                    dfs(nxt)
                    lowlinks[node] = min(lowlinks[node], lowlinks[nxt])
                elif nxt in on_stack:
                    lowlinks[node] = min(lowlinks[node], indices[nxt])

            if lowlinks[node] == indices[node]:
                comp: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    comp.append(w)
                    if w == node:
                        break
                if len(comp) > 1:
                    cycles.append(sorted(comp))

        for mod in sorted(self.modules):
            if mod not in indices:
                dfs(mod)
        return cycles

    def check_layer_rules(self, rules: Sequence[LayerRule]) -> list[LayerViolation]:
        violations: list[LayerViolation] = []
        for source, targets in sorted(self.internal_edges.items()):
            for target in sorted(targets):
                for rule in rules:
                    if source.startswith(rule.source_prefix) and target.startswith(
                        rule.forbidden_prefix
                    ):
                        violations.append(
                            LayerViolation(source_module=source, target_module=target, rule=rule)
                        )
        return violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "module_count": len(self.modules),
            "internal_edge_count": sum(len(v) for v in self.internal_edges.values()),
            "external_packages": sorted({p for pkgs in self.external_edges.values() for p in pkgs}),
            "cycles": self.find_circular_dependencies(),
            "modules": {
                mod: {
                    "depends_on": sorted(self.internal_edges.get(mod, ())),
                    "external": sorted(self.external_edges.get(mod, ())),
                    "metrics": metric.to_dict(),
                }
                for mod, metric in self.metrics().items()
            },
        }


class DependencyMapper:
    """Build a :class:`DependencyMap` from a scanned :class:`RepositoryIndex`."""

    def build(self, repo_index: RepositoryIndex) -> DependencyMap:
        dep_map = DependencyMap()
        path_to_mod = {path: _file_to_module(path) for path in repo_index.files}
        known_modules = set(path_to_mod.values())

        for mod in known_modules:
            dep_map.add_module(mod)

        for path, file_index in repo_index.files.items():
            source_mod = path_to_mod[path]
            for imp in file_index.imports:
                resolved = self._resolve_import(source_mod, path, imp, known_modules)
                if resolved is not None:
                    dep_map.add_internal_dependency(source_mod, resolved)
                else:
                    pkg = imp.module.split(".")[0] if imp.module else ""
                    if pkg:
                        dep_map.add_external_dependency(source_mod, pkg)
        return dep_map

    @staticmethod
    def _resolve_import(
        source_mod: str,
        file_path: str,
        imp: ImportRecord,
        known_modules: set[str],
    ) -> str | None:
        if imp.is_relative:
            if imp.module.startswith("."):
                # JS/TS relative path resolution
                base_dir = Path(file_path).parent
                candidate = (base_dir / imp.module).as_posix()
                cand_mod = _file_to_module(candidate)
                if cand_mod in known_modules:
                    return cand_mod
                return None
            # Python relative import resolution
            parts = source_mod.split(".")
            drop = max(1, imp.level)
            prefix = parts[:-drop] if drop <= len(parts) else []
            target = ".".join([*prefix, *imp.module.split(".")]) if imp.module else ".".join(prefix)
            if target in known_modules:
                return target
            return None

        if imp.module in known_modules:
            return imp.module

        # Match submodule imports like `from pkg.mod import Class`
        for name in imp.names:
            candidate = f"{imp.module}.{name}" if imp.module else name
            if candidate in known_modules:
                return candidate

        # Prefix fallback for parent package imports
        parts = imp.module.split(".")
        for end in range(len(parts) - 1, 0, -1):
            candidate = ".".join(parts[:end])
            if candidate in known_modules:
                return candidate
        return None


__all__ = [
    "DependencyMap",
    "DependencyMapper",
    "LayerRule",
    "LayerViolation",
    "ModuleMetrics",
]
