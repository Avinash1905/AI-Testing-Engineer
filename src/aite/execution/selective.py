"""Dependency-aware selective test planning and execution."""

from __future__ import annotations

import ast
import posixpath
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from aite.execution.base import ExecutionStatus, SuiteSummary, TestCaseSpec, TestResult, TestRunner


def _normalize_path(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/")).lstrip("./")


class DependencyGraph:
    """Directed graph mapping source modules to their direct and reverse dependents."""

    def __init__(self) -> None:
        self._imports: dict[str, set[str]] = defaultdict(set)
        self._dependents: dict[str, set[str]] = defaultdict(set)

    def add_edge(self, source: str, dependency: str) -> None:
        """Record that ``source`` depends on ``dependency``."""
        src = _normalize_path(source)
        dep = _normalize_path(dependency)
        if src == dep:
            return
        self._imports[src].add(dep)
        self._dependents[dep].add(src)

    def dependencies_of(self, source: str) -> frozenset[str]:
        """Return direct dependencies imported by ``source``."""
        return frozenset(self._imports.get(_normalize_path(source), ()))

    def direct_dependents(self, target: str) -> frozenset[str]:
        """Return modules that directly depend on ``target``."""
        return frozenset(self._dependents.get(_normalize_path(target), ()))

    def impacted_nodes(self, changed_files: Iterable[str]) -> set[str]:
        """Compute transitive closure of all nodes affected by ``changed_files``."""
        visited: set[str] = set()
        queue: deque[str] = deque()
        for path in changed_files:
            norm = _normalize_path(path)
            if norm not in visited:
                visited.add(norm)
                queue.append(norm)

        while queue:
            current = queue.popleft()
            for dependent in self._dependents.get(current, ()):
                if dependent not in visited:
                    visited.add(dependent)
                    queue.append(dependent)
        return visited

    @classmethod
    def from_mapping(cls, adjacency: Mapping[str, Iterable[str]]) -> DependencyGraph:
        """Build a graph from ``{module: [imported_dependencies]}``."""
        graph = cls()
        for source, deps in adjacency.items():
            for dep in deps:
                graph.add_edge(source, dep)
        return graph

    @classmethod
    def from_python_root(cls, root: Path, module_prefixes: Sequence[str] = ()) -> DependencyGraph:
        """Scan Python files under ``root`` and extract static import edges."""
        graph = cls()
        py_files = sorted(root.rglob("*.py"))
        module_to_rel: dict[str, str] = {}
        for py_file in py_files:
            rel = _normalize_path(py_file.relative_to(root).as_posix())
            mod_name = rel[:-3].replace("/", ".")
            if mod_name.endswith(".__init__"):
                mod_name = mod_name[:-9]
            module_to_rel[mod_name] = rel

        for py_file in py_files:
            rel = _normalize_path(py_file.relative_to(root).as_posix())
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                imported: list[str] = []
                if isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if module_prefixes and not node.module.startswith(tuple(module_prefixes)):
                        continue
                    imported.append(node.module)
                for target_mod in imported:
                    dep_rel = _resolve_module(target_mod, module_to_rel)
                    if dep_rel is not None:
                        graph.add_edge(rel, dep_rel)
        return graph


def _resolve_module(module_name: str, module_to_rel: Mapping[str, str]) -> str | None:
    if module_name in module_to_rel:
        return module_to_rel[module_name]
    parts = module_name.split(".")
    while parts:
        candidate = ".".join(parts)
        if candidate in module_to_rel:
            return module_to_rel[candidate]
        parts.pop()
    return None


@dataclass(frozen=True, slots=True)
class SelectionResult:
    """Result of selecting impacted tests for a set of changed files."""

    selected: tuple[TestCaseSpec, ...]
    skipped: tuple[TestCaseSpec, ...]
    impacted_files: frozenset[str]
    reasons: Mapping[str, str]

    @property
    def reduction_ratio(self) -> float:
        total = len(self.selected) + len(self.skipped)
        if total == 0:
            return 0.0
        return len(self.skipped) / total


class SelectiveTestPlanner:
    """Selects tests impacted by changed files using a :class:`DependencyGraph`."""

    def __init__(
        self,
        graph: DependencyGraph,
        always_run_tags: frozenset[str] = frozenset({"smoke", "always"}),
        global_trigger_files: frozenset[str] = frozenset(
            {"pyproject.toml", "requirements.txt", "conftest.py"}
        ),
    ) -> None:
        self._graph = graph
        self._always_run_tags = always_run_tags
        self._global_trigger_files = {_normalize_path(p) for p in global_trigger_files}

    def select(
        self,
        specs: Sequence[TestCaseSpec],
        changed_files: Iterable[str],
    ) -> SelectionResult:
        """Partition ``specs`` into selected and skipped test specifications."""
        norm_changed = {_normalize_path(f) for f in changed_files}
        if norm_changed & self._global_trigger_files:
            reasons = {spec.node_id: "global_config_changed" for spec in specs}
            return SelectionResult(
                selected=tuple(specs),
                skipped=(),
                impacted_files=frozenset(norm_changed),
                reasons=reasons,
            )

        impacted = self._graph.impacted_nodes(norm_changed)
        selected: list[TestCaseSpec] = []
        skipped: list[TestCaseSpec] = []
        reasons: dict[str, str] = {}

        for spec in specs:
            test_file = _normalize_path(spec.node_id.split("::", 1)[0])
            if spec.tags & self._always_run_tags:
                selected.append(spec)
                reasons[spec.node_id] = "always_run_tag"
            elif test_file in norm_changed:
                selected.append(spec)
                reasons[spec.node_id] = "test_file_modified"
            elif test_file in impacted:
                selected.append(spec)
                reasons[spec.node_id] = "transitive_dependency"
            else:
                skipped.append(spec)
                reasons[spec.node_id] = "unaffected"

        return SelectionResult(
            selected=tuple(selected),
            skipped=tuple(skipped),
            impacted_files=frozenset(impacted),
            reasons=reasons,
        )


class SelectiveTestRunner:
    """Runs impacted tests and emits synthetic skipped results for unaffected ones."""

    def __init__(self, runner: TestRunner, planner: SelectiveTestPlanner) -> None:
        self._runner = runner
        self._planner = planner

    def run_for_changes(
        self,
        specs: Sequence[TestCaseSpec],
        changed_files: Iterable[str],
    ) -> tuple[SuiteSummary, SelectionResult]:
        """Select impacted tests, execute them, and return summary plus selection."""
        selection = self._planner.select(specs, changed_files)
        results: list[TestResult] = []
        total_ms = 0.0

        for spec in selection.selected:
            res = self._runner.run_test(spec)
            results.append(res)
            total_ms += res.duration_ms

        for spec in selection.skipped:
            results.append(
                TestResult(
                    node_id=spec.node_id,
                    status=ExecutionStatus.SKIPPED,
                    duration_ms=0.0,
                    metadata={"selection_reason": selection.reasons[spec.node_id]},
                )
            )

        results.sort(key=lambda r: r.node_id)
        return SuiteSummary(results=tuple(results), total_duration_ms=total_ms), selection
