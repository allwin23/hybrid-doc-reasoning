"""Tests for trace detail UI page and CSV/Markdown audit export endpoints."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_export_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "export_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_trace_detail_page_and_csv_md_exports(client) -> None:
    q_resp = client.post(
        "/api/query",
        data=json.dumps({"query": "Which database stores billing quotas?"}),
        content_type="application/json",
    )
    assert q_resp.status_code == 200

    hist = client.get("/api/history").json()["history"]
    trace_id = hist[0]["id"]

    page = client.get(f"/traces/{trace_id}/")
    assert page.status_code == 200
    assert "Citation Verification Audit" in page.content.decode("utf-8")

    csv_resp = client.get("/api/history/export.csv")
    assert csv_resp.status_code == 200
    assert csv_resp["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
    assert len(rows) == 2
    assert rows[0][0] == "id"

    md_resp = client.get("/api/eval/export.md")
    assert md_resp.status_code == 200
    assert "Single-Paradigm Ablation" in md_resp.content.decode("utf-8")
