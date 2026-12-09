"""Tests for SSE streaming retrieval endpoint and batch query execution."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retrieval_web.models import QueryRunLog
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_stream_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "stream_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_sse_query_stream_emits_ordered_events_and_logs(client) -> None:
    resp = client.get(
        "/api/query/stream?query=Which+database+stores+billing+quotas%3F&strategy=auto&top_k=4"
    )
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/event-stream")
    raw_body = b"".join(resp.streaming_content).decode("utf-8")

    events = []
    for block in raw_body.strip().split("\n\n"):
        lines = block.splitlines()
        ev = lines[0].replace("event: ", "").strip()
        data = json.loads(lines[1].replace("data: ", "", 1))
        events.append((ev, data))

    names = [e[0] for e in events]
    assert names[0] == "routing"
    assert "adapter" in names
    assert "fusion" in names
    assert "verification" in names
    assert names[-1] == "done"
    assert "Postgres-Control-DB" in events[-1][1]["answer"]
    assert QueryRunLog.objects.count() == 1


@pytest.mark.django_db
def test_batch_query_api_and_validation(client) -> None:
    resp = client.post(
        "/api/query/batch",
        data=json.dumps(
            {
                "queries": [
                    "Which database stores billing quotas?",
                    "What is the key rotation interval for SOC2-CC6.1?",
                ],
                "strategy": "auto",
                "top_k": 3,
            }
        ),
        content_type="application/json",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 2
    assert body["p50_latency_ms"] >= 0
    assert len(body["results"]) == 2
    assert QueryRunLog.objects.count() == 2

    # Reject empty batch or >20 queries
    assert (
        client.post(
            "/api/query/batch",
            data=json.dumps({"queries": []}),
            content_type="application/json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/query/batch",
            data=json.dumps({"queries": ["q"] * 21}),
            content_type="application/json",
        ).status_code
        == 400
    )
