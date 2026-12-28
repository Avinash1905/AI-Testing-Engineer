"""REST/OpenAPI 3.x contract test parser and generator."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})
_NON_IDENT = re.compile(r"[^a-zA-Z0-9_]+")


def _slug(value: str) -> str:
    return _NON_IDENT.sub("_", value.strip("/")).strip("_").lower() or "root"


@dataclass(frozen=True, slots=True)
class ParameterContract:
    """Contract describing a single OpenAPI parameter."""

    name: str
    location: str
    required: bool = False
    schema: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EndpointContract:
    """Normalized representation of an OpenAPI operation."""

    method: str
    path: str
    operation_id: str
    parameters: tuple[ParameterContract, ...] = ()
    request_schema: Mapping[str, Any] | None = None
    response_schemas: Mapping[int, Mapping[str, Any]] = field(default_factory=dict)
    requires_auth: bool = False


@dataclass(frozen=True, slots=True)
class ContractTestCase:
    """Single generated REST contract test case."""

    name: str
    method: str
    path: str
    expected_status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    query: Mapping[str, Any] = field(default_factory=dict)
    body: Any = None
    expected_schema: Mapping[str, Any] | None = None
    tags: tuple[str, ...] = ()


class ContractTestGenerator:
    """Generates positive and negative contract tests from OpenAPI specifications."""

    def __init__(self, *, base_url: str = "http://localhost:8000", default_token: str = "test-token") -> None:
        self.base_url = base_url.rstrip("/")
        self.default_token = default_token

    def parse_spec(self, spec: Mapping[str, Any]) -> list[EndpointContract]:
        """Parse an OpenAPI 3.x dict into normalized endpoint contracts."""
        paths = spec.get("paths", {})
        global_security = bool(spec.get("security"))
        contracts: list[EndpointContract] = []

        for path, path_item in paths.items():
            if not isinstance(path_item, Mapping):
                continue
            shared_params = path_item.get("parameters", [])
            for method, op in path_item.items():
                lower = method.lower()
                if lower not in _HTTP_METHODS or not isinstance(op, Mapping):
                    continue
                raw_params = [*shared_params, *op.get("parameters", [])]
                params = tuple(self._parse_parameter(p, spec) for p in raw_params if isinstance(p, Mapping))
                req_schema = self._extract_request_schema(op, spec)
                resp_schemas = self._extract_response_schemas(op, spec)
                op_id = str(op.get("operationId") or f"{lower}_{_slug(path)}")
                requires_auth = bool(op.get("security")) if "security" in op else global_security
                contracts.append(
                    EndpointContract(
                        method=lower.upper(),
                        path=path,
                        operation_id=op_id,
                        parameters=params,
                        request_schema=req_schema,
                        response_schemas=resp_schemas,
                        requires_auth=requires_auth,
                    )
                )
        return contracts

    def generate_cases(self, contracts: Sequence[EndpointContract]) -> list[ContractTestCase]:
        """Produce happy-path, missing-auth, missing-required, and malformed-body cases."""
        cases: list[ContractTestCase] = []
        for contract in contracts:
            op_slug = _slug(contract.operation_id)
            path, query = self._materialize_params(contract.path, contract.parameters)
            headers = {"Accept": "application/json"}
            if contract.requires_auth:
                headers["Authorization"] = f"Bearer {self.default_token}"
            body = self._synthesize_value(contract.request_schema) if contract.request_schema else None
            success_status = self._pick_success_status(contract.response_schemas)

            cases.append(
                ContractTestCase(
                    name=f"test_{op_slug}_contract_ok",
                    method=contract.method,
                    path=path,
                    expected_status=success_status,
                    headers=headers,
                    query=query,
                    body=body,
                    expected_schema=contract.response_schemas.get(success_status),
                    tags=("contract", "positive"),
                )
            )
            if contract.requires_auth:
                unauth_headers = {k: v for k, v in headers.items() if k != "Authorization"}
                cases.append(
                    ContractTestCase(
                        name=f"test_{op_slug}_requires_auth",
                        method=contract.method,
                        path=path,
                        expected_status=401,
                        headers=unauth_headers,
                        query=query,
                        body=body,
                        tags=("contract", "security"),
                    )
                )
            required_query = [p.name for p in contract.parameters if p.location == "query" and p.required]
            if required_query:
                missing_q = {k: v for k, v in query.items() if k != required_query[0]}
                cases.append(
                    ContractTestCase(
                        name=f"test_{op_slug}_missing_{_slug(required_query[0])}",
                        method=contract.method,
                        path=path,
                        expected_status=400,
                        headers=headers,
                        query=missing_q,
                        body=body,
                        tags=("contract", "negative"),
                    )
                )
            if contract.request_schema and contract.request_schema.get("required"):
                cases.append(
                    ContractTestCase(
                        name=f"test_{op_slug}_empty_body_rejected",
                        method=contract.method,
                        path=path,
                        expected_status=422 if 422 in contract.response_schemas else 400,
                        headers=headers,
                        query=query,
                        body={},
                        tags=("contract", "negative"),
                    )
                )
        return cases

    def render_python(self, cases: Sequence[ContractTestCase]) -> str:
        """Render contract test cases as a standalone unittest-compatible Python module."""
        lines = [
            '"""Generated REST/OpenAPI contract tests."""',
            "",
            "from __future__ import annotations",
            "",
            "import json",
            "from typing import Any, Callable",
            "",
            "RequestFn = Callable[[str, str, dict[str, str], dict[str, Any], Any], tuple[int, Any]]",
            "",
            f'DEFAULT_BASE_URL = {self.base_url!r}',
            "",
        ]
        for case in cases:
            lines.extend(
                [
                    f"def {case.name}(request_fn: RequestFn) -> None:",
                    f"    headers = {dict(case.headers)!r}",
                    f"    query = {dict(case.query)!r}",
                    f"    payload = json.loads({json.dumps(case.body)!r})",
                    f"    status, _body = request_fn({case.method!r}, {case.path!r}, headers, query, payload)",
                    f"    assert status == {case.expected_status}, f'Expected {case.expected_status}, got {{status}}'",
                    "",
                ]
            )
        return "\n".join(lines).rstrip() + "\n"

    def _resolve_ref(self, node: Mapping[str, Any], spec: Mapping[str, Any]) -> Mapping[str, Any]:
        ref = node.get("$ref")
        if not isinstance(ref, str) or not ref.startswith("#/"):
            return node
        current: Any = spec
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if isinstance(current, Mapping) and part in current:
                current = current[part]
            else:
                return node
        return current if isinstance(current, Mapping) else node

    def _parse_parameter(self, raw: Mapping[str, Any], spec: Mapping[str, Any]) -> ParameterContract:
        resolved = self._resolve_ref(raw, spec)
        schema = resolved.get("schema", {})
        if isinstance(schema, Mapping):
            schema = self._resolve_ref(schema, spec)
        return ParameterContract(
            name=str(resolved.get("name", "param")),
            location=str(resolved.get("in", "query")),
            required=bool(resolved.get("required", False)),
            schema=schema if isinstance(schema, Mapping) else {},
        )

    def _extract_request_schema(self, op: Mapping[str, Any], spec: Mapping[str, Any]) -> Mapping[str, Any] | None:
        req = op.get("requestBody")
        if not isinstance(req, Mapping):
            return None
        req = self._resolve_ref(req, spec)
        content = req.get("content", {})
        json_media = content.get("application/json", {}) if isinstance(content, Mapping) else {}
        schema = json_media.get("schema") if isinstance(json_media, Mapping) else None
        return self._resolve_ref(schema, spec) if isinstance(schema, Mapping) else None

    def _extract_response_schemas(
        self, op: Mapping[str, Any], spec: Mapping[str, Any]
    ) -> dict[int, Mapping[str, Any]]:
        result: dict[int, Mapping[str, Any]] = {}
        responses = op.get("responses", {})
        if not isinstance(responses, Mapping):
            return result
        for code_str, resp in responses.items():
            if not str(code_str).isdigit() or not isinstance(resp, Mapping):
                continue
            resolved = self._resolve_ref(resp, spec)
            content = resolved.get("content", {})
            json_media = content.get("application/json", {}) if isinstance(content, Mapping) else {}
            schema = json_media.get("schema", {}) if isinstance(json_media, Mapping) else {}
            result[int(code_str)] = self._resolve_ref(schema, spec) if isinstance(schema, Mapping) else {}
        return result

    def _materialize_params(
        self, path_template: str, params: Sequence[ParameterContract]
    ) -> tuple[str, dict[str, Any]]:
        path = path_template
        query: dict[str, Any] = {}
        for param in params:
            sample = self._synthesize_value(param.schema)
            if param.location == "path":
                path = path.replace(f"{{{param.name}}}", str(sample))
            elif param.location == "query":
                query[param.name] = sample
        return path, query

    def _synthesize_value(self, schema: Mapping[str, Any] | None, depth: int = 0) -> Any:
        if not schema or depth > 5:
            return None
        if "example" in schema:
            return schema["example"]
        if "default" in schema:
            return schema["default"]
        if "enum" in schema and schema["enum"]:
            return schema["enum"][0]
        tp = schema.get("type")
        if tp == "string":
            fmt = schema.get("format")
            if fmt == "email":
                return "user@example.com"
            if fmt == "uuid":
                return "00000000-0000-4000-8000-000000000001"
            if fmt == "date-time":
                return "2026-01-01T00:00:00Z"
            return "sample"
        if tp == "integer":
            return int(schema.get("minimum", 1))
        if tp == "number":
            return float(schema.get("minimum", 1.0))
        if tp == "boolean":
            return True
        if tp == "array":
            item_schema = schema.get("items")
            return [self._synthesize_value(item_schema, depth + 1)] if isinstance(item_schema, Mapping) else []
        if tp == "object" or "properties" in schema:
            props = schema.get("properties", {})
            if isinstance(props, Mapping):
                return {k: self._synthesize_value(v, depth + 1) for k, v in props.items() if isinstance(v, Mapping)}
            return {}
        return "value"

    @staticmethod
    def _pick_success_status(responses: Mapping[int, Any]) -> int:
        success = sorted(code for code in responses if 200 <= code < 300)
        return success[0] if success else 200
