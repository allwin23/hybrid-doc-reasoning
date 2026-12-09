"""Tests for the Prometheus-compatible /api/metrics exposition endpoint."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_metrics_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "metrics_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_prometheus_metrics_endpoint_reports_live_counters(client) -> None:
    client.post(
        "/api/query",
        data=json.dumps({"query": "Which database stores billing quotas?"}),
        content_type="application/json",
    )
    # Second identical query exercises LRU cache hit counter
    client.post(
        "/api/query",
        data=json.dumps({"query": "Which database stores billing quotas?"}),
        content_type="application/json",
    )

    resp = client.get("/api/metrics")
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/plain")
    body = resp.content.decode("utf-8")
    assert "hdr_documents_total 4" in body
    assert "hdr_queries_total 2" in body
    assert "hdr_cache_hits_total 1" in body
    assert "hdr_avg_grounding_score 1.0000" in body
