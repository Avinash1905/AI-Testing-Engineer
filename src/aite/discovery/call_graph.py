"""Call-graph construction, Tarjan cycle detection, and reachability queries."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from aite.discovery.base import RepositoryIndex


@dataclass(frozen=True, slots=True)
class CallEdge:
    """Directed edge representing a call from ``caller`` to ``callee``."""

    caller: str
    callee: str
    file_path: str
    line: int
    resolved: bool = True


@dataclass(slots=True)
class CallGraph:
    """Directed symbol call graph supporting reachability and cycle analysis."""

    nodes: set[str] = field(default_factory=set)
    edges: list[CallEdge] = field(default_factory=list)
    _outgoing: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    _incoming: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def add_node(self, symbol: str) -> None:
        self.nodes.add(symbol)

    def add_edge(self, edge: CallEdge) -> None:
        self.nodes.add(edge.caller)
        self.nodes.add(edge.callee)
        self.edges.append(edge)
        self._outgoing[edge.caller].add(edge.callee)
        self._incoming[edge.callee].add(edge.caller)

    def callees_of(self, symbol: str) -> set[str]:
        return set(self._outgoing.get(symbol, ()))

    def callers_of(self, symbol: str) -> set[str]:
        return set(self._incoming.get(symbol, ()))

    def transitive_callees(self, symbol: str, *, max_depth: int | None = None) -> set[str]:
        return self._bfs(symbol, self._outgoing, max_depth=max_depth)

    def transitive_callers(self, symbol: str, *, max_depth: int | None = None) -> set[str]:
        return self._bfs(symbol, self._incoming, max_depth=max_depth)

    def _bfs(
        self,
        start: str,
        adjacency: dict[str, set[str]],
        *,
        max_depth: int | None,
    ) -> set[str]:
        visited: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(start, 0)])
        while queue:
            current, depth = queue.popleft()
            if max_depth is not None and depth >= max_depth:
                continue
            for nxt in adjacency.get(current, ()):
                if nxt == start or nxt in visited:
                    continue
                visited.add(nxt)
                queue.append((nxt, depth + 1))
        return visited

    def shortest_path(self, source: str, target: str) -> list[str] | None:
        """Find the shortest call path from ``source`` to ``target`` using BFS."""
        if source not in self.nodes or target not in self.nodes:
            return None
        if source == target:
            return [source]
        visited: set[str] = {source}
        queue: deque[list[str]] = deque([[source]])
        while queue:
            path = queue.popleft()
            last = path[-1]
            for nxt in sorted(self._outgoing.get(last, ())):
                if nxt == target:
                    return [*path, nxt]
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append([*path, nxt])
        return None

    def find_cycles(self) -> list[list[str]]:
        """Detect all strongly connected components forming cycles via Tarjan's algorithm."""
        index_counter = 0
        stack: list[str] = []
        on_stack: set[str] = set()
        indices: dict[str, int] = {}
        lowlinks: dict[str, int] = {}
        cycles: list[list[str]] = []

        def strongconnect(node: str) -> None:
            nonlocal index_counter
            indices[node] = index_counter
            lowlinks[node] = index_counter
            index_counter += 1
            stack.append(node)
            on_stack.add(node)

            for neighbor in sorted(self._outgoing.get(node, ())):
                if neighbor not in indices:
                    strongconnect(neighbor)
                    lowlinks[node] = min(lowlinks[node], lowlinks[neighbor])
                elif neighbor in on_stack:
                    lowlinks[node] = min(lowlinks[node], indices[neighbor])

            if lowlinks[node] == indices[node]:
                scc: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    scc.append(w)
                    if w == node:
                        break
                if len(scc) > 1 or (len(scc) == 1 and node in self._outgoing.get(node, ())):
                    cycles.append(sorted(scc))

        for node in sorted(self.nodes):
            if node not in indices:
                strongconnect(node)
        return cycles

    def entry_points(self) -> list[str]:
        """Return nodes with zero incoming callers."""
        return sorted(n for n in self.nodes if not self._incoming.get(n))

    def leaf_nodes(self) -> list[str]:
        """Return nodes with zero outgoing callees."""
        return sorted(n for n in self.nodes if not self._outgoing.get(n))

    def degree_metrics(self) -> dict[str, dict[str, int]]:
        return {
            node: {
                "fan_in": len(self._incoming.get(node, ())),
                "fan_out": len(self._outgoing.get(node, ())),
            }
            for node in sorted(self.nodes)
        }

    def to_dot(self) -> str:
        """Render the graph in Graphviz DOT format."""
        lines = ["digraph CallGraph {", "  rankdir=LR;"]
        seen_pairs: set[tuple[str, str]] = set()
        for edge in self.edges:
            pair = (edge.caller, edge.callee)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            c1 = edge.caller.replace('"', '\\"')
            c2 = edge.callee.replace('"', '\\"')
            lines.append(f'  "{c1}" -> "{c2}";')
        lines.append("}")
        return "\n".join(lines)

    def summary(self) -> dict[str, Any]:
        cycles = self.find_cycles()
        return {
            "node_count": len(self.nodes),
            "edge_count": len(self.edges),
            "cycle_count": len(cycles),
            "entry_point_count": len(self.entry_points()),
            "leaf_count": len(self.leaf_nodes()),
        }


class CallGraphBuilder:
    """Resolve raw :class:`CallSite` entries in a :class:`RepositoryIndex`."""

    def __init__(self, *, include_unresolved: bool = False) -> None:
        self._include_unresolved = include_unresolved

    def build(self, repo_index: RepositoryIndex) -> CallGraph:
        graph = CallGraph()
        qualified_set: set[str] = set()
        by_short_name: dict[str, list[str]] = defaultdict(list)

        for sym in repo_index.all_symbols():
            graph.add_node(sym.qualified_name)
            qualified_set.add(sym.qualified_name)
            by_short_name[sym.name].append(sym.qualified_name)

        for file_index in repo_index.files.values():
            for call in file_index.calls:
                target, resolved = self._resolve_callee(
                    call.caller,
                    call.callee,
                    qualified_set,
                    by_short_name,
                )
                if not resolved and not self._include_unresolved:
                    continue
                graph.add_edge(
                    CallEdge(
                        caller=call.caller,
                        callee=target,
                        file_path=call.file_path,
                        line=call.line,
                        resolved=resolved,
                    )
                )
        return graph

    @staticmethod
    def _resolve_callee(
        caller: str,
        raw_callee: str,
        qualified_set: set[str],
        by_short_name: dict[str, list[str]],
    ) -> tuple[str, bool]:
        if raw_callee in qualified_set:
            return raw_callee, True

        if raw_callee.startswith(("self.", "this.")):
            method = raw_callee.split(".", 1)[1]
            caller_parts = caller.split(".")
            if len(caller_parts) >= 2:
                candidate = ".".join([*caller_parts[:-1], method])
                if candidate in qualified_set:
                    return candidate, True

        short = raw_callee.split(".")[-1]
        candidates = by_short_name.get(short, [])
        if len(candidates) == 1:
            return candidates[0], True
        if len(candidates) > 1:
            caller_prefix = caller.rsplit(".", 1)[0] if "." in caller else ""
            same_module = [c for c in candidates if caller_prefix and c.startswith(caller_prefix)]
            if len(same_module) == 1:
                return same_module[0], True
            return candidates[0], True
        return raw_callee, False


__all__ = ["CallEdge", "CallGraph", "CallGraphBuilder"]
