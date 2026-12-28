"""Integration tests for the `aite` API app factory, SDK client, and benchmark."""

from __future__ import annotations

from aite.api.app import FASTAPI_AVAILABLE, FallbackApp, create_app
from aite.api.client import AiteClient
from aite.eval.benchmark import run_synthetic_benchmark


def test_create_app_health_endpoint() -> None:
    app = create_app()
    if FASTAPI_AVAILABLE:
        try:
            from fastapi.testclient import TestClient
        except ImportError:
            return
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "aite"
        assert "X-Request-ID" in resp.headers
    else:
        assert isinstance(app, FallbackApp)
        status, body = app.dispatch("GET", "/health")
        assert status == 200
        assert body["status"] == "ok"


def test_client_headers_include_bearer_token() -> None:
    client = AiteClient(base_url="http://localhost:9000/", api_key="secret-token")
    headers = client._headers()
    assert client.base_url == "http://localhost:9000"
    assert headers["Authorization"] == "Bearer secret-token"


def test_synthetic_benchmark_runs_and_scores() -> None:
    report = run_synthetic_benchmark(num_samples=2)
    assert report["cases_total"] == 2
    assert 0.0 <= report["average_composite_score"] <= 100.0
    assert len(report["results"]) == 2
