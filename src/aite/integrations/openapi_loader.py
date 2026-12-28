"""OpenAPI 3.x JSON specification loader with local $ref resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

_HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})


class OpenAPILoadError(ValueError):
    """Raised when an OpenAPI 3.x specification is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class OpenAPIParameter:
    """Normalized parameter definition for an OpenAPI operation."""

    name: str
    location: str  # query | path | header | cookie
    required: bool
    schema: dict[str, Any] = field(default_factory=dict)
    description: str = ""


@dataclass(frozen=True, slots=True)
class OpenAPIOperation:
    """Normalized HTTP endpoint operation extracted from an OpenAPI document."""

    method: str
    path: str
    operation_id: str
    summary: str
    tags: tuple[str, ...]
    parameters: tuple[OpenAPIParameter, ...]
    request_schema: dict[str, Any] | None
    responses: dict[str, dict[str, Any]]
    requires_auth: bool = False


@dataclass(frozen=True, slots=True)
class OpenAPISpec:
    """Parsed OpenAPI 3.x specification ready for contract test generation."""

    openapi_version: str
    title: str
    version: str
    servers: tuple[str, ...]
    operations: tuple[OpenAPIOperation, ...]
    schemas: dict[str, dict[str, Any]]

    def find_operation(self, method: str, path: str) -> OpenAPIOperation | None:
        """Locate an operation by HTTP method and path template."""
        target = method.upper()
        for op in self.operations:
            if op.method == target and op.path == path:
                return op
        return None

    def by_tag(self, tag: str) -> list[OpenAPIOperation]:
        """Return operations annotated with the given tag."""
        return [op for op in self.operations if tag in op.tags]


class OpenAPILoader:
    """Loads, validates, and resolves local `$ref` pointers in OpenAPI 3.x specs."""

    def __init__(self, max_ref_depth: int = 8) -> None:
        self.max_ref_depth = max(1, max_ref_depth)

    def load_json(self, json_text: str) -> OpenAPISpec:
        """Parse an OpenAPI 3.x specification from a JSON string."""
        try:
            raw = json.loads(json_text)
        except json.JSONDecodeError as exc:
            raise OpenAPILoadError(f"Invalid OpenAPI JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise OpenAPILoadError("OpenAPI document root must be a JSON object.")
        return self.load_dict(raw)

    def load_dict(self, document: dict[str, Any]) -> OpenAPISpec:
        """Validate and normalize an already-decoded OpenAPI 3.x dictionary."""
        version = str(document.get("openapi", ""))
        if not version.startswith("3."):
            raise OpenAPILoadError(f"Unsupported OpenAPI version: {version!r} (expected 3.x).")
        info = document.get("info")
        if not isinstance(info, dict) or not info.get("title"):
            raise OpenAPILoadError("OpenAPI spec must include info.title.")
        paths = document.get("paths")
        if not isinstance(paths, dict):
            raise OpenAPILoadError("OpenAPI spec must include a 'paths' object.")

        servers = tuple(
            str(entry["url"])
            for entry in document.get("servers", ())
            if isinstance(entry, dict) and "url" in entry
        )
        root_security = bool(document.get("security"))

        components = document.get("components", {})
        raw_schemas = components.get("schemas", {}) if isinstance(components, dict) else {}
        schemas = {
            name: self._resolve_refs(schema, document, 0, set())
            for name, schema in raw_schemas.items()
            if isinstance(schema, dict)
        }

        operations: list[OpenAPIOperation] = []
        for path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            resolved_path_item = self._resolve_refs(path_item, document, 0, set())
            shared_params = resolved_path_item.get("parameters", ())
            for method, op_raw in resolved_path_item.items():
                if method.lower() not in _HTTP_METHODS or not isinstance(op_raw, dict):
                    continue
                op_id = str(op_raw.get("operationId") or f"{method.lower()}_{path.strip('/').replace('/', '_')}")
                merged_params = self._merge_parameters(
                    shared_params, op_raw.get("parameters", ()), document
                )
                req_schema = self._extract_request_schema(op_raw, document)
                responses = self._extract_responses(op_raw, document)
                security = op_raw.get("security")
                requires_auth = bool(security) if security is not None else root_security
                operations.append(
                    OpenAPIOperation(
                        method=method.upper(),
                        path=path,
                        operation_id=op_id,
                        summary=str(op_raw.get("summary", "")),
                        tags=tuple(str(t) for t in op_raw.get("tags", ())),
                        parameters=merged_params,
                        request_schema=req_schema,
                        responses=responses,
                        requires_auth=requires_auth,
                    )
                )

        return OpenAPISpec(
            openapi_version=version,
            title=str(info["title"]),
            version=str(info.get("version", "0.0.0")),
            servers=servers,
            operations=tuple(operations),
            schemas=schemas,
        )

    def _merge_parameters(
        self,
        path_params: Any,
        op_params: Any,
        root: dict[str, Any],
    ) -> tuple[OpenAPIParameter, ...]:
        merged: dict[tuple[str, str], OpenAPIParameter] = {}
        for source in (path_params, op_params):
            if not isinstance(source, list):
                continue
            for item in source:
                if not isinstance(item, dict):
                    continue
                resolved = self._resolve_refs(item, root, 0, set())
                name = str(resolved.get("name", ""))
                location = str(resolved.get("in", "query"))
                if not name:
                    continue
                merged[(name, location)] = OpenAPIParameter(
                    name=name,
                    location=location,
                    required=bool(resolved.get("required", location == "path")),
                    schema=resolved.get("schema", {}) if isinstance(resolved.get("schema"), dict) else {},
                    description=str(resolved.get("description", "")),
                )
        return tuple(merged.values())

    def _extract_request_schema(
        self,
        op_raw: dict[str, Any],
        root: dict[str, Any],
    ) -> dict[str, Any] | None:
        req_body = op_raw.get("requestBody")
        if not isinstance(req_body, dict):
            return None
        resolved_body = self._resolve_refs(req_body, root, 0, set())
        content = resolved_body.get("content", {})
        if not isinstance(content, dict):
            return None
        json_media = content.get("application/json") or next(iter(content.values()), None)
        if not isinstance(json_media, dict):
            return None
        schema = json_media.get("schema")
        if not isinstance(schema, dict):
            return None
        return self._resolve_refs(schema, root, 0, set())

    def _extract_responses(
        self,
        op_raw: dict[str, Any],
        root: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        raw_responses = op_raw.get("responses", {})
        if not isinstance(raw_responses, dict):
            return {}
        parsed: dict[str, dict[str, Any]] = {}
        for code, entry in raw_responses.items():
            if not isinstance(entry, dict):
                continue
            resolved = self._resolve_refs(entry, root, 0, set())
            content = resolved.get("content", {})
            schema: dict[str, Any] | None = None
            if isinstance(content, dict):
                json_media = content.get("application/json")
                if isinstance(json_media, dict) and isinstance(json_media.get("schema"), dict):
                    schema = self._resolve_refs(json_media["schema"], root, 0, set())
            parsed[str(code)] = {
                "description": str(resolved.get("description", "")),
                "schema": schema,
            }
        return parsed

    def _resolve_refs(
        self,
        node: Any,
        root: dict[str, Any],
        depth: int,
        seen: set[str],
    ) -> Any:
        if depth > self.max_ref_depth:
            return node
        if isinstance(node, list):
            return [self._resolve_refs(item, root, depth + 1, seen) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            if ref in seen:
                return {"$circular_ref": ref}
            target = self._lookup_pointer(root, ref)
            merged = self._resolve_refs(target, root, depth + 1, seen | {ref})
            if isinstance(merged, dict) and len(node) > 1:
                extras = {
                    k: self._resolve_refs(v, root, depth + 1, seen)
                    for k, v in node.items()
                    if k != "$ref"
                }
                return {**merged, **extras}
            return merged
        return {k: self._resolve_refs(v, root, depth + 1, seen) for k, v in node.items()}

    @staticmethod
    def _lookup_pointer(root: dict[str, Any], pointer: str) -> Any:
        parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[2:].split("/")]
        current: Any = root
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                raise OpenAPILoadError(f"Unresolved $ref pointer: {pointer!r}")
        return current
