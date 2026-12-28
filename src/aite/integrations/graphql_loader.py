"""Lightweight pure-stdlib GraphQL SDL schema loader."""

from __future__ import annotations

from dataclasses import dataclass, field
import re

_BLOCK_COMMENT_RE = re.compile(r'"""[\s\S]*?"""|"[^"\n]*"')
_LINE_COMMENT_RE = re.compile(r"#[^\n]*")
_TYPE_HEADER_RE = re.compile(
    r"\b(?P<kind>type|input|interface|enum|scalar)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s+implements\s+(?P<impl>[A-Za-z0-9_&\s]+))?"
    r"(?:\s*@[A-Za-z0-9_()\"':,\s]*)?"
    r"(?:\s*\{(?P<body>[^}]*)\})?"
)
_FIELD_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s*\((?P<args>[^)]*)\))?"
    r"\s*:\s*(?P<type>[A-Za-z0-9_\[\]!]+)"
)
_ARG_RE = re.compile(
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?P<type>[A-Za-z0-9_\[\]!]+)"
    r"(?:\s*=\s*(?P<default>[^,\n]+))?"
)


@dataclass(frozen=True, slots=True)
class GraphQLArgument:
    """Argument declaration on a GraphQL field."""

    name: str
    type_expr: str
    default: str | None = None

    @property
    def required(self) -> bool:
        return self.type_expr.endswith("!") and self.default is None


@dataclass(frozen=True, slots=True)
class GraphQLField:
    """Field declaration inside a GraphQL object, input, or interface type."""

    name: str
    type_expr: str
    arguments: tuple[GraphQLArgument, ...] = ()

    @property
    def is_list(self) -> bool:
        return "[" in self.type_expr

    @property
    def is_non_null(self) -> bool:
        return self.type_expr.endswith("!")

    @property
    def base_type(self) -> str:
        return self.type_expr.replace("[", "").replace("]", "").replace("!", "").strip()


@dataclass(frozen=True, slots=True)
class GraphQLType:
    """Parsed GraphQL SDL type definition."""

    kind: str  # type | input | interface | enum | scalar
    name: str
    fields: tuple[GraphQLField, ...] = ()
    enum_values: tuple[str, ...] = ()
    implements: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GraphQLSchema:
    """Indexed representation of a parsed GraphQL SDL document."""

    types: dict[str, GraphQLType] = field(default_factory=dict)

    @property
    def queries(self) -> tuple[GraphQLField, ...]:
        q = self.types.get("Query")
        return q.fields if q is not None else ()

    @property
    def mutations(self) -> tuple[GraphQLField, ...]:
        m = self.types.get("Mutation")
        return m.fields if m is not None else ()

    @property
    def subscriptions(self) -> tuple[GraphQLField, ...]:
        s = self.types.get("Subscription")
        return s.fields if s is not None else ()

    def get_type(self, name: str) -> GraphQLType | None:
        return self.types.get(name)

    def missing_references(self) -> list[str]:
        """Return field/argument type references not defined in the schema or builtins."""
        builtins = {"ID", "String", "Int", "Float", "Boolean"}
        known = builtins | set(self.types)
        missing: set[str] = set()
        for gql_type in self.types.values():
            for fld in gql_type.fields:
                if fld.base_type not in known:
                    missing.add(fld.base_type)
                for arg in fld.arguments:
                    base = arg.type_expr.replace("[", "").replace("]", "").replace("!", "")
                    if base not in known:
                        missing.add(base)
        return sorted(missing)


class GraphQLSchemaLoader:
    """Parses GraphQL Schema Definition Language (SDL) into structured models."""

    def load(self, sdl_text: str) -> GraphQLSchema:
        """Strip comments/descriptions and parse SDL definitions."""
        cleaned = _BLOCK_COMMENT_RE.sub(" ", sdl_text)
        cleaned = _LINE_COMMENT_RE.sub("", cleaned)

        types: dict[str, GraphQLType] = {}
        for match in _TYPE_HEADER_RE.finditer(cleaned):
            kind = match.group("kind")
            name = match.group("name")
            raw_impl = match.group("impl") or ""
            implements = tuple(
                part.strip() for part in raw_impl.split("&") if part.strip()
            )
            body = (match.group("body") or "").strip()

            if kind == "enum":
                enum_values = tuple(
                    tok
                    for tok in re.split(r"[\s,]+", body)
                    if tok and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tok)
                )
                types[name] = GraphQLType(
                    kind=kind,
                    name=name,
                    enum_values=enum_values,
                )
            elif kind == "scalar":
                types[name] = GraphQLType(kind=kind, name=name)
            else:
                fields = self._parse_fields(body)
                types[name] = GraphQLType(
                    kind=kind,
                    name=name,
                    fields=fields,
                    implements=implements,
                )
        return GraphQLSchema(types=types)

    def _parse_fields(self, body: str) -> tuple[GraphQLField, ...]:
        fields: list[GraphQLField] = []
        # Collapse multi-line argument lists into single logical declarations
        normalized = self._collapse_parentheses(body)
        for line in normalized.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            match = _FIELD_RE.match(stripped)
            if not match:
                continue
            args_raw = match.group("args") or ""
            arguments = self._parse_arguments(args_raw) if args_raw.strip() else ()
            fields.append(
                GraphQLField(
                    name=match.group("name"),
                    type_expr=match.group("type"),
                    arguments=arguments,
                )
            )
        return tuple(fields)

    @staticmethod
    def _parse_arguments(args_raw: str) -> tuple[GraphQLArgument, ...]:
        args: list[GraphQLArgument] = []
        for match in _ARG_RE.finditer(args_raw):
            default = match.group("default")
            args.append(
                GraphQLArgument(
                    name=match.group("name"),
                    type_expr=match.group("type"),
                    default=default.strip() if default is not None else None,
                )
            )
        return tuple(args)

    @staticmethod
    def _collapse_parentheses(text: str) -> str:
        out: list[str] = []
        depth = 0
        for ch in text:
            if ch == "(":
                depth += 1
                out.append(ch)
            elif ch == ")":
                depth = max(0, depth - 1)
                out.append(ch)
            elif ch == "\n" and depth > 0:
                out.append(" ")
            else:
                out.append(ch)
        return "".join(out)
