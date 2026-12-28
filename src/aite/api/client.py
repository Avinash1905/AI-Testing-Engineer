"""Python SDK client for the AI-Testing-Engineer (`aite`) API.

Prefers `httpx` when installed and falls back to `urllib.request` so the SDK
remains functional without extra dependencies.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from urllib import request as urllib_request

try:
    import httpx

    HTTPX_AVAILABLE = True
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]
    HTTPX_AVAILABLE = False


class AiteClientError(RuntimeError):
    """Raised when an API call returns an error or cannot be completed."""


class AiteClient:
    """Synchronous HTTP client for the `aite` REST API."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self.base_url}{path}"
        headers = self._headers()

        if HTTPX_AVAILABLE and httpx is not None:
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.request(method, url, json=payload, headers=headers)
                    response.raise_for_status()
                    return response.json()
            except Exception as exc:
                raise AiteClientError(f"{method} {url} failed: {exc}") from exc

        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib_request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib_request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except Exception as exc:
            raise AiteClientError(f"{method} {url} failed: {exc}") from exc

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health")

    def scan(self, repo_path: str) -> Dict[str, Any]:
        return self._request("POST", "/api/v1/scan", {"repo_path": repo_path})

    def generate(
        self,
        repo_path: str,
        *,
        targets: Optional[List[str]] = None,
        framework: str = "pytest",
        include_edge_cases: bool = True,
        max_tests_per_target: int = 5,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/generate",
            {
                "repo_path": repo_path,
                "targets": targets or [],
                "framework": framework,
                "include_edge_cases": include_edge_cases,
                "max_tests_per_target": max_tests_per_target,
            },
        )

    def run_tests(
        self,
        repo_path: str,
        *,
        command: str = "pytest",
        shards: int = 1,
        retries: int = 1,
        targets: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/runs",
            {
                "repo_path": repo_path,
                "command": command,
                "shards": shards,
                "retries": retries,
                "targets": targets or [],
            },
        )

    def list_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        return self._request("GET", f"/api/v1/runs?limit={limit}")

    def get_coverage(self, run_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/api/v1/coverage/{run_id}")

    def list_flaky(self) -> List[Dict[str, Any]]:
        return self._request("GET", "/api/v1/flaky")

    def suggest_repair(
        self, run_id: str, test_name: str, error_message: str, source_snippet: str = ""
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/repair",
            {
                "run_id": run_id,
                "test_name": test_name,
                "error_message": error_message,
                "source_snippet": source_snippet,
            },
        )
