"""Edge-case and negative-input hardening tests across ingestion, adapters, and API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.ingest import ingest_file
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_edge_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "edge_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


def test_ingest_rejects_non_object_json_and_clamps_inverted_bbox(tmp_path: Path) -> None:
    bad_json = tmp_path / "list_doc.json"
    bad_json.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        ingest_file(bad_json, pages_dir=tmp_path / "pages")

    inverted_box_doc = tmp_path / "clamped.json"
    inverted_box_doc.write_text(
        json.dumps(
            {
                "doc_id": "clamped_doc",
                "title": "Clamped BBox Test",
                "pages": [
                    {
                        "page_number": 1,
                        "sections": [{"level": 1, "title": "Intro", "text": "Service-A connects to Service-B."}],
                        "visual_regions": [
                            {
                                "region_id": "r1",
                                "region_type": "table",
                                "title": "Inverted Box",
                                "bbox": [0.9, 0.8, 0.2, 0.3],
                                "headers": ["Col"],
                                "rows": [["Val"]],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rec = ingest_file(inverted_box_doc, pages_dir=tmp_path / "pages")
    assert rec.doc_id == "clamped_doc"
    assert (tmp_path / "pages" / "clamped_doc_p1.png").exists()


def test_empty_and_punctuation_queries_do_not_crash(tmp_path: Path) -> None:
    md = tmp_path / "code_only.md"
    md.write_text("```python\nprint('hello')\n```\n", encoding="utf-8")
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([md], persist=False)

    resp = engine.query("??? !!! ---", strategy="auto")
    assert resp.abstained is True


@pytest.mark.django_db
def test_django_edge_case_input_validation_and_path_traversal(client) -> None:
    # Non-string paths -> 400 instead of 500 TypeError
    assert (
        client.post(
            "/api/ingest",
            data=json.dumps({"paths": [123]}),
            content_type="application/json",
        ).status_code
        == 400
    )

    # Bool top_k -> 400
    assert (
        client.post(
            "/api/query",
            data=json.dumps({"query": "test", "top_k": True}),
            content_type="application/json",
        ).status_code
        == 400
    )

    # Corrupt JSON upload -> 400 cleanly
    bad_upload = SimpleUploadedFile("broken.json", b"{not-json", content_type="application/json")
    assert client.post("/api/ingest/upload", {"file": bad_upload}).status_code == 400

    # Path traversal on /pages/ -> 404
    assert client.get("/pages/../../etc/passwd").status_code == 404
