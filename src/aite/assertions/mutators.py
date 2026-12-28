"""AST-based single-site Python mutation operator engine."""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Sequence


class MutationKind(str, Enum):
    """Supported semantic mutation operator categories."""

    ARITHMETIC = "arithmetic"
    COMPARISON = "comparison"
    BOOLEAN_OP = "boolean_op"
    CONSTANT = "constant"
    NEGATE_IF = "negate_if"
    RETURN_NONE = "return_none"


@dataclass(frozen=True, slots=True)
class Mutant:
    """Single mutated variant of a Python source module."""

    mutant_id: str
    kind: MutationKind
    line: int
    description: str
    original_snippet: str
    mutated_snippet: str
    source: str


_ARITH_SWAPS: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Mult,
    ast.Mod: ast.Mult,
}

_COMP_SWAPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}


class ASTMutationEngine:
    """Discovers mutation sites in Python source and emits single-change mutants."""

    def __init__(
        self,
        *,
        enabled_kinds: Sequence[MutationKind] | None = None,
        max_mutants: int = 100,
    ) -> None:
        self.enabled_kinds = frozenset(enabled_kinds or list(MutationKind))
        self.max_mutants = max(1, max_mutants)

    def generate(self, source: str, *, module_prefix: str = "m") -> list[Mutant]:
        """Parse ``source`` and return up to ``max_mutants`` syntactically valid mutants."""
        base_tree = ast.parse(source)
        sites = self._collect_sites(base_tree)
        mutants: list[Mutant] = []

        for index, (path_indices, kind, desc, orig, mut_snippet, mutator_fn) in enumerate(sites, start=1):
            if len(mutants) >= self.max_mutants:
                break
            tree_copy = copy.deepcopy(base_tree)
            target_node = self._node_at_path(tree_copy, path_indices)
            line = getattr(target_node, "lineno", 1)
            mutator_fn(target_node)
            ast.fix_missing_locations(tree_copy)
            mutated_source = ast.unparse(tree_copy) + "\n"
            mutants.append(
                Mutant(
                    mutant_id=f"{module_prefix}_{index:04d}",
                    kind=kind,
                    line=line,
                    description=desc,
                    original_snippet=orig,
                    mutated_snippet=mut_snippet,
                    source=mutated_source,
                )
            )
        return mutants

    def _collect_sites(
        self,
        tree: ast.AST,
    ) -> list[tuple[tuple[tuple[str, int | None], ...], MutationKind, str, str, str, Callable[[ast.AST], None]]]:
        sites: list[
            tuple[tuple[tuple[str, int | None], ...], MutationKind, str, str, str, Callable[[ast.AST], None]]
        ] = []

        def _walk(node: ast.AST, path: tuple[tuple[str, int | None], ...]) -> None:
            if isinstance(node, ast.BinOp) and MutationKind.ARITHMETIC in self.enabled_kinds:
                replacement = _ARITH_SWAPS.get(type(node.op))
                if replacement is not None:
                    orig = ast.unparse(node.op)
                    rep_instance = replacement()
                    rep_str = rep_instance.__class__.__name__

                    def _apply_arith(n: ast.AST, cls: type[ast.operator] = replacement) -> None:
                        assert isinstance(n, ast.BinOp)
                        n.op = cls()

                    sites.append((path, MutationKind.ARITHMETIC, f"Swap {type(node.op).__name__} -> {rep_str}", orig, rep_str, _apply_arith))

            elif isinstance(node, ast.Compare) and MutationKind.COMPARISON in self.enabled_kinds:
                for idx, op in enumerate(node.ops):
                    replacement = _COMP_SWAPS.get(type(op))
                    if replacement is not None:
                        def _apply_cmp(n: ast.AST, i: int = idx, cls: type[ast.cmpop] = replacement) -> None:
                            assert isinstance(n, ast.Compare)
                            n.ops[i] = cls()

                        sites.append(
                            (
                                path,
                                MutationKind.COMPARISON,
                                f"Swap {type(op).__name__} -> {replacement.__name__}",
                                type(op).__name__,
                                replacement.__name__,
                                _apply_cmp,
                            )
                        )

            elif isinstance(node, ast.BoolOp) and MutationKind.BOOLEAN_OP in self.enabled_kinds:
                replacement = ast.Or if isinstance(node.op, ast.And) else ast.And

                def _apply_bool(n: ast.AST, cls: type[ast.boolop] = replacement) -> None:
                    assert isinstance(n, ast.BoolOp)
                    n.op = cls()

                sites.append(
                    (
                        path,
                        MutationKind.BOOLEAN_OP,
                        f"Swap {type(node.op).__name__} -> {replacement.__name__}",
                        type(node.op).__name__,
                        replacement.__name__,
                        _apply_bool,
                    )
                )

            elif isinstance(node, ast.If) and MutationKind.NEGATE_IF in self.enabled_kinds:
                orig = ast.unparse(node.test)

                def _apply_negate(n: ast.AST) -> None:
                    assert isinstance(n, ast.If)
                    n.test = ast.UnaryOp(op=ast.Not(), operand=copy.deepcopy(n.test))

                sites.append((path, MutationKind.NEGATE_IF, "Negate if condition", orig, f"not ({orig})", _apply_negate))

            elif isinstance(node, ast.Return) and node.value is not None and MutationKind.RETURN_NONE in self.enabled_kinds:
                if not (isinstance(node.value, ast.Constant) and node.value.value is None):
                    orig = ast.unparse(node)

                    def _apply_ret_none(n: ast.AST) -> None:
                        assert isinstance(n, ast.Return)
                        n.value = ast.Constant(value=None)

                    sites.append((path, MutationKind.RETURN_NONE, "Replace return value with None", orig, "return None", _apply_ret_none))

            elif isinstance(node, ast.Constant) and MutationKind.CONSTANT in self.enabled_kinds:
                if isinstance(node.value, bool):
                    new_val = not node.value

                    def _apply_bool_const(n: ast.AST, val: bool = new_val) -> None:
                        assert isinstance(n, ast.Constant)
                        n.value = val

                    sites.append((path, MutationKind.CONSTANT, f"Flip bool {node.value} -> {new_val}", repr(node.value), repr(new_val), _apply_bool_const))
                elif isinstance(node.value, int):
                    new_val_int = node.value + 1

                    def _apply_int_const(n: ast.AST, val: int = new_val_int) -> None:
                        assert isinstance(n, ast.Constant)
                        n.value = val

                    sites.append((path, MutationKind.CONSTANT, f"Bump int {node.value} -> {new_val_int}", repr(node.value), repr(new_val_int), _apply_int_const))

            for field_name, field_value in ast.iter_fields(node):
                if isinstance(field_value, ast.AST):
                    _walk(field_value, (*path, (field_name, None)))
                elif isinstance(field_value, list):
                    for idx, item in enumerate(field_value):
                        if isinstance(item, ast.AST):
                            _walk(item, (*path, (field_name, idx)))

        _walk(tree, ())
        return sites

    @staticmethod
    def _node_at_path(root: ast.AST, path: tuple[tuple[str, int | None], ...]) -> ast.AST:
        current: ast.AST = root
        for field_name, idx in path:
            attr = getattr(current, field_name)
            current = attr[idx] if idx is not None else attr
        return current
