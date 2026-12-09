"""Tests for QueryFeedback submission, validation, Admin changelist, and trace UI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retrieval_web.models import QueryFeedback
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_fb_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "fb_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_trace_feedback_endpoint_and_validation(client, admin_client) -> None:
    client.post(
        "/api/query",
        data=json.dumps({"query": "Which database stores billing quotas?"}),
        content_type="application/json",
    )
    trace_id = client.get("/api/history").json()["history"][0]["id"]

    ok = client.post(
        f"/api/traces/{trace_id}/feedback",
        data=json.dumps({"rating": 1, "comment": "Exact citation"}),
        content_type="application/json",
    )
    assert ok.status_code == 201
    assert QueryFeedback.objects.count() == 1

    # Reject invalid rating values
    assert (
        client.post(
            f"/api/traces/{trace_id}/feedback",
            data=json.dumps({"rating": 5}),
            content_type="application/json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/traces/{trace_id}/feedback",
            data=json.dumps({"rating": True}),
            content_type="application/json",
        ).status_code
        == 400
    )

    detail = client.get(f"/traces/{trace_id}/")
    assert detail.status_code == 200
    assert "Exact citation" in detail.content.decode("utf-8")
    assert admin_client.get("/admin/retrieval_web/queryfeedback/").status_code == 200
