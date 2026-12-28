"""Edge-case, null, empty, and extreme-value input synthesizer."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from enum import Enum
from types import NoneType, UnionType
from typing import Any, Mapping, Sequence, Union, get_args, get_origin


class EdgeCaseKind(str, Enum):
    """Classification describing why an edge-case value is interesting."""

    NULL = "null"
    EMPTY = "empty"
    BOUNDARY = "boundary"
    UNICODE = "unicode"
    WHITESPACE = "whitespace"
    OVERFLOW = "overflow"
    SPECIAL_FLOAT = "special_float"
    NESTED = "nested"
    SECURITY = "security"


@dataclass(frozen=True, slots=True)
class EdgeCase:
    """Single synthesized edge-case value with rationale."""

    label: str
    value: Any
    kind: EdgeCaseKind
    rationale: str


@dataclass(frozen=True, slots=True)
class EdgeCaseConfig:
    """Controls which categories of synthetic edge cases are emitted."""

    include_null: bool = True
    include_unicode: bool = True
    include_security_strings: bool = True
    include_special_floats: bool = True
    long_string_length: int = 4096
    max_int_magnitude: int = (1 << 63) - 1
    nesting_depth: int = 5


class EdgeCaseSynthesizer:
    """Generates targeted edge cases from Python types or annotation strings."""

    def __init__(self, config: EdgeCaseConfig | None = None) -> None:
        self.config = config or EdgeCaseConfig()

    def for_type(self, tp: Any) -> list[EdgeCase]:
        """Synthesize edge cases for a runtime type or typing annotation."""
        cases: list[EdgeCase] = []
        if self.config.include_null and tp is not NoneType:
            cases.append(EdgeCase("none", None, EdgeCaseKind.NULL, "Null/None input check."))

        origin = get_origin(tp)
        args = get_args(tp)

        if origin in (Union, UnionType):
            for member in args:
                if member is NoneType:
                    continue
                cases.extend(self._dedupe([c for c in self.for_type(member) if c.kind != EdgeCaseKind.NULL]))
            return self._dedupe(cases)

        if tp is bool:
            cases.extend(
                [
                    EdgeCase("false", False, EdgeCaseKind.BOUNDARY, "Boolean false branch."),
                    EdgeCase("true", True, EdgeCaseKind.BOUNDARY, "Boolean true branch."),
                ]
            )
        elif tp is int:
            cases.extend(self._int_cases())
        elif tp is float:
            cases.extend(self._float_cases())
        elif tp is str:
            cases.extend(self._str_cases())
        elif tp is bytes:
            cases.extend(self._bytes_cases())
        elif tp is list or origin is list:
            cases.extend(self._list_cases(args[0] if args else Any))
        elif tp is dict or origin is dict:
            cases.extend(self._dict_cases(args[0] if len(args) > 0 else str, args[1] if len(args) > 1 else Any))
        elif tp is set or origin is set:
            cases.extend(
                [
                    EdgeCase("empty_set", set(), EdgeCaseKind.EMPTY, "Empty set handling."),
                    EdgeCase("singleton_set", {0}, EdgeCaseKind.BOUNDARY, "Single-element set."),
                ]
            )
        elif tp is tuple or origin is tuple:
            cases.append(EdgeCase("empty_tuple", (), EdgeCaseKind.EMPTY, "Empty tuple handling."))
        elif tp is dt.date:
            cases.extend(
                [
                    EdgeCase("min_date", dt.date.min, EdgeCaseKind.BOUNDARY, "Minimum calendar date."),
                    EdgeCase("max_date", dt.date.max, EdgeCaseKind.BOUNDARY, "Maximum calendar date."),
                    EdgeCase("leap_day", dt.date(2024, 2, 29), EdgeCaseKind.BOUNDARY, "Leap-year date."),
                ]
            )
        elif tp is dt.datetime:
            cases.extend(
                [
                    EdgeCase("epoch_utc", dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), EdgeCaseKind.BOUNDARY, "Unix epoch UTC."),
                    EdgeCase("naive_now", dt.datetime(2024, 1, 1, 0, 0, 0), EdgeCaseKind.BOUNDARY, "Timezone-naive timestamp."),
                ]
            )
        elif isinstance(tp, type) and issubclass(tp, Enum):
            members = list(tp)
            if members:
                cases.append(EdgeCase("first_enum", members[0], EdgeCaseKind.BOUNDARY, "First enum member."))
                if len(members) > 1:
                    cases.append(EdgeCase("last_enum", members[-1], EdgeCaseKind.BOUNDARY, "Last enum member."))
        elif tp is NoneType:
            cases.append(EdgeCase("none", None, EdgeCaseKind.NULL, "Literal None value."))
        else:
            cases.extend(
                [
                    EdgeCase("empty_str_fallback", "", EdgeCaseKind.EMPTY, "Generic empty string."),
                    EdgeCase("zero_fallback", 0, EdgeCaseKind.BOUNDARY, "Generic zero value."),
                ]
            )
        return self._dedupe(cases)

    def synthesize_vectors(
        self,
        signature: Mapping[str, Any],
        defaults: Mapping[str, Any],
        *,
        max_cases_per_param: int | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        """Generate one-at-a-time mutated argument dicts using ``defaults`` as baseline."""
        vectors: list[tuple[str, dict[str, Any]]] = [("baseline", dict(defaults))]
        for param_name, tp in signature.items():
            cases = self.for_type(tp)
            if max_cases_per_param is not None:
                cases = cases[:max_cases_per_param]
            for case in cases:
                payload = dict(defaults)
                payload[param_name] = case.value
                vectors.append((f"{param_name}:{case.label}", payload))
        return vectors

    def _int_cases(self) -> list[EdgeCase]:
        big = self.config.max_int_magnitude
        return [
            EdgeCase("zero", 0, EdgeCaseKind.BOUNDARY, "Additive identity / divisor risk."),
            EdgeCase("one", 1, EdgeCaseKind.BOUNDARY, "Smallest positive integer."),
            EdgeCase("neg_one", -1, EdgeCaseKind.BOUNDARY, "Smallest negative integer."),
            EdgeCase("int64_max", big, EdgeCaseKind.OVERFLOW, "Upper signed 64-bit limit."),
            EdgeCase("int64_min", -big - 1, EdgeCaseKind.OVERFLOW, "Lower signed 64-bit limit."),
        ]

    def _float_cases(self) -> list[EdgeCase]:
        cases = [
            EdgeCase("zero_float", 0.0, EdgeCaseKind.BOUNDARY, "Floating-point zero."),
            EdgeCase("neg_zero", -0.0, EdgeCaseKind.SPECIAL_FLOAT, "Negative signed zero."),
            EdgeCase("tiny", 1e-12, EdgeCaseKind.BOUNDARY, "Near-zero epsilon value."),
            EdgeCase("large", 1e308, EdgeCaseKind.OVERFLOW, "Near IEEE-754 max float."),
        ]
        if self.config.include_special_floats:
            cases.extend(
                [
                    EdgeCase("nan", math.nan, EdgeCaseKind.SPECIAL_FLOAT, "Not-a-number propagation."),
                    EdgeCase("pos_inf", math.inf, EdgeCaseKind.SPECIAL_FLOAT, "Positive infinity."),
                    EdgeCase("neg_inf", -math.inf, EdgeCaseKind.SPECIAL_FLOAT, "Negative infinity."),
                ]
            )
        return cases

    def _str_cases(self) -> list[EdgeCase]:
        cases = [
            EdgeCase("empty_str", "", EdgeCaseKind.EMPTY, "Zero-length string."),
            EdgeCase("spaces", "   \t\n\r  ", EdgeCaseKind.WHITESPACE, "Whitespace-only string."),
            EdgeCase("long_str", "a" * self.config.long_string_length, EdgeCaseKind.OVERFLOW, "Buffer/length stress test."),
            EdgeCase("nul_byte", "abc\x00def", EdgeCaseKind.BOUNDARY, "Embedded NUL character."),
        ]
        if self.config.include_unicode:
            cases.extend(
                [
                    EdgeCase("unicode_cjk", "テスト文字列", EdgeCaseKind.UNICODE, "Multi-byte CJK code points."),
                    EdgeCase("emoji_zwj", "👩🏽‍💻🚀", EdgeCaseKind.UNICODE, "Multi-codepoint grapheme cluster."),
                    EdgeCase("rtl_override", "\u202eabc", EdgeCaseKind.UNICODE, "Right-to-left bidi control char."),
                ]
            )
        if self.config.include_security_strings:
            cases.extend(
                [
                    EdgeCase("sql_probe", "' OR '1'='1", EdgeCaseKind.SECURITY, "SQL escaping probe."),
                    EdgeCase("path_traversal", "../../etc/passwd", EdgeCaseKind.SECURITY, "Path normalization probe."),
                    EdgeCase("template_probe", "{{7*7}}", EdgeCaseKind.SECURITY, "Template injection probe."),
                ]
            )
        return cases

    def _bytes_cases(self) -> list[EdgeCase]:
        return [
            EdgeCase("empty_bytes", b"", EdgeCaseKind.EMPTY, "Zero-length bytes object."),
            EdgeCase("nul_bytes", b"\x00\x01\xff", EdgeCaseKind.BOUNDARY, "Non-UTF-8 binary sequence."),
            EdgeCase("long_bytes", b"x" * self.config.long_string_length, EdgeCaseKind.OVERFLOW, "Large binary buffer."),
        ]

    def _list_cases(self, item_type: Any) -> list[EdgeCase]:
        item_cases = [c for c in self.for_type(item_type) if c.kind != EdgeCaseKind.OVERFLOW][:2]
        nested: Any = []
        for _ in range(self.config.nesting_depth):
            nested = [nested]
        cases = [
            EdgeCase("empty_list", [], EdgeCaseKind.EMPTY, "Empty list handling."),
            EdgeCase("singleton_list", [item_cases[0].value if item_cases else None], EdgeCaseKind.BOUNDARY, "Single-element list."),
            EdgeCase("nested_list", nested, EdgeCaseKind.NESTED, "Deeply nested list structure."),
        ]
        return cases

    def _dict_cases(self, key_type: Any, val_type: Any) -> list[EdgeCase]:
        _ = (key_type, val_type)
        nested: Any = {"leaf": 1}
        for level in range(self.config.nesting_depth):
            nested = {f"level_{level}": nested}
        return [
            EdgeCase("empty_dict", {}, EdgeCaseKind.EMPTY, "Empty mapping handling."),
            EdgeCase("nested_dict", nested, EdgeCaseKind.NESTED, "Deeply nested mapping."),
        ]

    @staticmethod
    def _dedupe(cases: Sequence[EdgeCase]) -> list[EdgeCase]:
        seen: set[tuple[str, str]] = set()
        result: list[EdgeCase] = []
        for case in cases:
            if isinstance(case.value, float) and math.isnan(case.value):
                key = (case.label, "nan")
            else:
                key = (case.label, repr(case.value))
            if key not in seen:
                seen.add(key)
                result.append(case)
        return result
