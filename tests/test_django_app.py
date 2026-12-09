"""Integration tests for Django ORM, views, REST API, and management commands."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from retrieval_web.models import BenchmarkRun, IndexedDocument, QueryRunLog
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_data_dir(settings, tmp_path: Path):
    settings.DATA_DIR = tmp_path / "django_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    yield
    reset_engine_cache()


@pytest.mark.django_db
def test_django_views_and_rest_api_end_to_end(client) -> None:
    # Health endpoint auto-bootstraps fixtures and syncs ORM
    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["framework"] == "django"
    assert payload["stats"]["documents"] == 4
    assert IndexedDocument.objects.count() == 4

    # Workbench, Corpus Explorer, and Document Detail pages
    assert client.get("/").status_code == 200
    assert client.get("/corpus/").status_code == 200
    detail = client.get("/corpus/platform_architecture_spec/")
    assert detail.status_code == 200
    assert "Regional Failover Policy" in detail.content.decode("utf-8")

    # Documents JSON API
    docs_resp = client.get("/api/documents")
    assert docs_resp.status_code == 200
    assert len(docs_resp.json()["documents"]) == 4

    doc_json = client.get("/api/documents/q3_operations_report")
    assert doc_json.status_code == 200
    assert doc_json.json()["page_count"] == 2

    # Query API (4-paradigm auto + HippoRAG override) + QueryRunLog persistence
    q_resp = client.post(
        "/api/query",
        data=json.dumps(
            {
                "query": "Trace which team owns Redis-Cluster-EU whose eviction triggered INC-408",
                "strategy": "hippo",
                "top_k": 5,
            }
        ),
        content_type="application/json",
    )
    assert q_resp.status_code == 200
    q_data = q_resp.json()
    assert q_data["routing"]["query_intent"] == "associative_ppr"
    assert q_data["hippo_paths"]
    assert QueryRunLog.objects.count() == 1

    # History API
    hist = client.get("/api/history")
    assert hist.status_code == 200
    assert len(hist.json()["history"]) == 1

    # Upload API
    uploaded = SimpleUploadedFile(
        "smoke_notes.md",
        b"# Smoke Notes\n\n## 1. Service\nAlpha-Proxy routes to Beta-Worker.\n",
        content_type="text/markdown",
    )
    up_resp = client.post("/api/ingest/upload", {"file": uploaded})
    assert up_resp.status_code == 200
    assert IndexedDocument.objects.filter(doc_id="smoke_notes").exists()

    # Rendered PNG page image serving
    img_resp = client.get("/pages/q3_operations_report_p2.png")
    assert img_resp.status_code == 200

    # Delete uploaded document and verify cleanup
    del_resp = client.delete("/api/documents/smoke_notes")
    assert del_resp.status_code == 200
    assert not IndexedDocument.objects.filter(doc_id="smoke_notes").exists()
    assert client.delete("/api/documents/nonexistent_doc").status_code == 404


@pytest.mark.django_db
def test_django_api_validation_errors(client) -> None:
    assert client.post("/api/query", data="{bad-json", content_type="application/json").status_code == 400
    assert client.post(
        "/api/query",
        data=json.dumps({"query": "", "strategy": "auto"}),
        content_type="application/json",
    ).status_code == 400
    assert client.post(
        "/api/query",
        data=json.dumps({"query": "test", "strategy": "unknown_strat"}),
        content_type="application/json",
    ).status_code == 400
    assert client.post("/api/ingest", data=json.dumps({}), content_type="application/json").status_code == 400
    assert client.get("/api/history?limit=abc").status_code == 400
    assert client.get("/api/eval/summary?run=true&top_k=xyz").status_code == 400

    bad_upload = SimpleUploadedFile("malware.exe", b"MZ", content_type="application/octet-stream")
    assert client.post("/api/ingest/upload", {"file": bad_upload}).status_code == 400
    empty_upload = SimpleUploadedFile("empty.md", b"", content_type="text/markdown")
    assert client.post("/api/ingest/upload", {"file": empty_upload}).status_code == 400


@pytest.mark.django_db
def test_django_management_commands() -> None:
    out = StringIO()
    call_command("ingest_corpus", stdout=out)
    parsed = json.loads(out.getvalue())
    assert len(parsed["ingested"]) == 4

    q_out = StringIO()
    call_command("run_query", "Which database stores billing quotas?", "--strategy", "auto", stdout=q_out)
    q_parsed = json.loads(q_out.getvalue())
    assert "Postgres-Control-DB" in q_parsed["answer"]

    b_out = StringIO()
    call_command("run_benchmark", "--top-k", "5", stdout=b_out)
    b_parsed = json.loads(b_out.getvalue())
    assert b_parsed["hybrid"]["citation_accuracy"] >= 0.9
    assert BenchmarkRun.objects.count() == 1
