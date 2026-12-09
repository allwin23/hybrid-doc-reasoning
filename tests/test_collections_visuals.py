"""Tests for collection stats/clear APIs, KG entity filter API, and Visual Gallery page."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from retrieval_web.models import IndexedDocument
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_col_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "col_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_collections_entities_and_visual_gallery(client) -> None:
    # Visual Gallery HTML
    vis_page = client.get("/visuals/?region_type=table")
    assert vis_page.status_code == 200
    assert "ColPali Visual Regions Gallery" in vis_page.content.decode("utf-8")

    # KG Entities API
    ent_resp = client.get("/api/graph/entities?q=Redis")
    assert ent_resp.status_code == 200
    assert ent_resp.json()["count"] >= 1
    assert any("Redis" in e["name"] for e in ent_resp.json()["entities"])

    # Upload doc into custom collection and verify /api/collections + clear
    up = SimpleUploadedFile("custom_col.md", b"# Custom\nSvc-X routes to Svc-Y.\n", content_type="text/markdown")
    assert client.post("/api/ingest/upload", {"file": up, "collection": "temp_ws"}).status_code == 200

    cols = client.get("/api/collections").json()["collections"]
    names = {c["collection"]: c["documents"] for c in cols}
    assert names["default"] == 4
    assert names["temp_ws"] == 1

    clr = client.post("/api/collections/temp_ws/clear", data=json.dumps({}), content_type="application/json")
    assert clr.status_code == 200
    assert clr.json()["removed_documents"] == 1
    assert not IndexedDocument.objects.filter(collection="temp_ws").exists()
