"""Pure-stdlib JSON Schema validator and structural matcher."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .base import AssertionResult, AssertionRule, Severity


@dataclass(frozen=True, slots=True)
class SchemaViolation:
    """Single validation mismatch discovered at a JSON path."""

    path: str
    message: str
    expected: Any = None
    actual: Any = None


class JsonSchemaMatcher:
    """Validates Python values against a practical subset of JSON Schema Draft 2020-12."""

    def validate(self, value: Any, schema: Mapping[str, Any]) -> list[SchemaViolation]:
        violations: list[SchemaViolation] = []
        self._check(value, schema, "$", violations)
        return violations

    def _check(
        self,
        value: Any,
        schema: Mapping[str, Any],
        path: str,
        out: list[SchemaViolation],
    ) -> None:
        if "const" in schema and value != schema["const"]:
            out.append(SchemaViolation(path, "Value does not match const", schema["const"], value))
            return

        if "enum" in schema and not any(value == item and type(value) is type(item) for item in schema["enum"]):
            out.append(SchemaViolation(path, "Value not in enum", list(schema["enum"]), value))

        if "type" in schema:
            expected_type = schema["type"]
            allowed = expected_type if isinstance(expected_type, list) else [expected_type]
            if not any(self._matches_type(value, tp) for tp in allowed):
                out.append(SchemaViolation(path, f"Expected type {allowed}", allowed, type(value).__name__))
                return

        if "anyOf" in schema:
            branches = schema["anyOf"]
            if not any(not self.validate(value, b) for b in branches):
                out.append(SchemaViolation(path, "Value did not match anyOf branches", len(branches), value))

        if "oneOf" in schema:
            branches = schema["oneOf"]
            matches = sum(1 for b in branches if not self.validate(value, b))
            if matches != 1:
                out.append(SchemaViolation(path, f"Expected exactly 1 oneOf match, got {matches}", 1, matches))

        if isinstance(value, str):
            self._check_string(value, schema, path, out)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            self._check_number(value, schema, path, out)
        elif isinstance(value, list):
            self._check_array(value, schema, path, out)
        elif isinstance(value, Mapping):
            self._check_object(value, schema, path, out)

    def _check_string(
        self, value: str, schema: Mapping[str, Any], path: str, out: list[SchemaViolation]
    ) -> None:
        if "minLength" in schema and len(value) < int(schema["minLength"]):
            out.append(SchemaViolation(path, "String shorter than minLength", schema["minLength"], len(value)))
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            out.append(SchemaViolation(path, "String longer than maxLength", schema["maxLength"], len(value)))
        if "pattern" in schema and re.search(str(schema["pattern"]), value) is None:
            out.append(SchemaViolation(path, "String does not match pattern", schema["pattern"], value))

    def _check_number(
        self, value: int | float, schema: Mapping[str, Any], path: str, out: list[SchemaViolation]
    ) -> None:
        if "minimum" in schema and value < schema["minimum"]:
            out.append(SchemaViolation(path, "Number below minimum", schema["minimum"], value))
        if "maximum" in schema and value > schema["maximum"]:
            out.append(SchemaViolation(path, "Number above maximum", schema["maximum"], value))
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            out.append(SchemaViolation(path, "Number not above exclusiveMinimum", schema["exclusiveMinimum"], value))
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            out.append(SchemaViolation(path, "Number not below exclusiveMaximum", schema["exclusiveMaximum"], value))
        if "multipleOf" in schema and schema["multipleOf"] > 0:
            divisor = schema["multipleOf"]
            remainder = value % divisor
            if abs(remainder) > 1e-9 and abs(remainder - divisor) > 1e-9:
                out.append(SchemaViolation(path, "Number not a multipleOf divisor", divisor, value))

    def _check_array(
        self, value: list[Any], schema: Mapping[str, Any], path: str, out: list[SchemaViolation]
    ) -> None:
        if "minItems" in schema and len(value) < int(schema["minItems"]):
            out.append(SchemaViolation(path, "Array has fewer items than minItems", schema["minItems"], len(value)))
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            out.append(SchemaViolation(path, "Array has more items than maxItems", schema["maxItems"], len(value)))
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in value:
                if item in seen:
                    out.append(SchemaViolation(path, "Array contains duplicate items", "unique", item))
                    break
                seen.append(item)
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for idx, item in enumerate(value):
                self._check(item, item_schema, f"{path}[{idx}]", out)

    def _check_object(
        self, value: Mapping[Any, Any], schema: Mapping[str, Any], path: str, out: list[SchemaViolation]
    ) -> None:
        props = schema.get("properties", {})
        required: Sequence[str] = schema.get("required", ())
        for key in required:
            if key not in value:
                out.append(SchemaViolation(f"{path}.{key}", "Missing required property", key, None))
        for key, prop_schema in props.items():
            if key in value and isinstance(prop_schema, Mapping):
                self._check(value[key], prop_schema, f"{path}.{key}", out)
        additional = schema.get("additionalProperties", True)
        if additional is False:
            extras = sorted(str(k) for k in value if k not in props)
            for extra in extras:
                out.append(SchemaViolation(f"{path}.{extra}", "Unexpected additional property", None, value[extra]))
        elif isinstance(additional, Mapping):
            for k, v in value.items():
                if k not in props:
                    self._check(v, additional, f"{path}.{k}", out)

    @staticmethod
    def _matches_type(value: Any, json_type: str) -> bool:
        if json_type == "null":
            return value is None
        if json_type == "boolean":
            return isinstance(value, bool)
        if json_type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if json_type == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if json_type == "string":
            return isinstance(value, str)
        if json_type == "array":
            return isinstance(value, list)
        if json_type == "object":
            return isinstance(value, Mapping)
        return False


class StructuralMatcher:
    """Matches actual payloads against template patterns supporting wildcards and callables."""

    ANY = object()

    def match(self, actual: Any, pattern: Any, path: str = "$") -> list[SchemaViolation]:
        if pattern is self.ANY:
            return []
        if callable(pattern):
            try:
                ok = bool(pattern(actual))
            except Exception as exc:  # noqa: BLE001
                return [SchemaViolation(path, f"Matcher raised {type(exc).__name__}: {exc}", pattern, actual)]
            return [] if ok else [SchemaViolation(path, "Custom predicate matcher failed", pattern, actual)]
        if isinstance(pattern, Mapping):
            if not isinstance(actual, Mapping):
                return [SchemaViolation(path, "Expected mapping", dict, type(actual).__name__)]
            violations: list[SchemaViolation] = []
            for key, sub_pattern in pattern.items():
                if key not in actual:
                    violations.append(SchemaViolation(f"{path}.{key}", "Missing expected key", key, None))
                else:
                    violations.extend(self.match(actual[key], sub_pattern, f"{path}.{key}"))
            return violations
        if isinstance(pattern, (list, tuple)):
            if not isinstance(actual, (list, tuple)) or len(actual) != len(pattern):
                return [SchemaViolation(path, "Sequence length mismatch", len(pattern), len(actual) if isinstance(actual, (list, tuple)) else None)]
            violations = []
            for idx, (act_item, pat_item) in enumerate(zip(actual, pattern)):
                violations.extend(self.match(act_item, pat_item, f"{path}[{idx}]"))
            return violations
        if actual != pattern or type(actual) is not type(pattern):
            return [SchemaViolation(path, "Exact value mismatch", pattern, actual)]
        return []


class JsonSchemaRule(AssertionRule):
    """``AssertionRule`` adapter backed by ``JsonSchemaMatcher``."""

    def __init__(
        self,
        name: str,
        schema: Mapping[str, Any],
        *,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.schema = dict(schema)
        self._matcher = JsonSchemaMatcher()

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        violations = self._matcher.validate(actual, self.schema)
        if not violations:
            return AssertionResult(self.name, True, "Schema validation passed", self.severity)
        first = violations[0]
        return AssertionResult(
            rule_name=self.name,
            passed=False,
            message=f"{len(violations)} violation(s); first at {first.path}: {first.message}",
            severity=self.severity,
            path=first.path,
            expected=first.expected,
            actual=first.actual,
            metadata={"violation_count": len(violations)},
        )
