"""Tests for WorkspaceAPIKey authentication, collection scoping, rate limiting, and key CLI."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from retrieval_web.models import WorkspaceAPIKey
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_auth_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "auth_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    monkeypatch.setenv("RATE_LIMIT_RPM", "120")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_api_key_auth_collection_scope_and_revocation(client, monkeypatch) -> None:
    monkeypatch.setenv("REQUIRE_API_KEY", "true")

    # Missing key -> 401
    r_unauth = client.post(
        "/api/query",
        data=json.dumps({"query": "test"}),
        content_type="application/json",
    )
    assert r_unauth.status_code == 401

    # Issue scoped key via management command
    out = StringIO()
    call_command("create_api_key", "sec-reader", "--collection", "security", "--rpm", "20", stdout=out)
    issued = json.loads(out.getvalue())
    raw_key = issued["api_key"]
    prefix = issued["key_prefix"]

    # Wrong collection -> 403
    r_forbidden = client.post(
        "/api/query",
        data=json.dumps({"query": "test", "collection": "default"}),
        content_type="application/json",
        HTTP_X_API_KEY=raw_key,
    )
    assert r_forbidden.status_code == 403

    # Allowed collection via Bearer header -> 200
    r_ok = client.get(
        "/api/documents?collection=security",
        HTTP_AUTHORIZATION=f"Bearer {raw_key}",
    )
    assert r_ok.status_code == 200

    # Revoke key via management command -> subsequent request returns 401
    rev_out = StringIO()
    call_command("revoke_api_key", prefix, stdout=rev_out)
    assert json.loads(rev_out.getvalue())["revoked_count"] == 1
    assert not WorkspaceAPIKey.objects.get(key_prefix=prefix).is_active

    r_revoked = client.get("/api/documents", HTTP_X_API_KEY=raw_key)
    assert r_revoked.status_code == 401


@pytest.mark.django_db
def test_sliding_window_rate_limit_returns_429(client, monkeypatch) -> None:
    monkeypatch.setenv("REQUIRE_API_KEY", "true")
    _, raw_key = WorkspaceAPIKey.issue_key("burst-test", rate_limit_rpm=2)

    assert client.get("/api/documents", HTTP_X_API_KEY=raw_key).status_code == 200
    assert client.get("/api/documents", HTTP_X_API_KEY=raw_key).status_code == 200
    limited = client.get("/api/documents", HTTP_X_API_KEY=raw_key)
    assert limited.status_code == 429
    assert "Retry-After" in limited
