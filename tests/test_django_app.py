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
    # Health & schema probes
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    schema = client.get("/api/schema")
    assert schema.status_code == 200
    assert len(schema.json()["endpoints"]) >= 10

    # Health endpoint auto-bootstraps fixtures and syncs ORM
    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["framework"] == "django"
    assert payload["stats"]["documents"] == 4
    assert IndexedDocument.objects.count() == 4

    # Workbench, Corpus Explorer, Document Detail, Graph Explorer, and Jobs pages
    assert client.get("/").status_code == 200
    assert client.get("/corpus/?q=platform&doc_type=markdown").status_code == 200
    assert client.get("/graph/?entity=Redis-Cluster-EU&hops=2").status_code == 200
    assert client.get("/jobs/").status_code == 200
    detail = client.get("/corpus/platform_architecture_spec/")
    assert detail.status_code == 200
    assert "Regional Failover Policy" in detail.content.decode("utf-8")

    # Documents JSON API with search & pagination
    docs_resp = client.get("/api/documents?page=1&page_size=2")
    assert docs_resp.status_code == 200
    docs_json_body = docs_resp.json()
    assert docs_json_body["total"] == 4
    assert len(docs_json_body["documents"]) == 2
    assert docs_json_body["num_pages"] == 2

    filtered_docs = client.get("/api/documents?q=q3_operations")
    assert filtered_docs.status_code == 200
    assert filtered_docs.json()["total"] == 1

    doc_json = client.get("/api/documents/q3_operations_report")
    assert doc_json.status_code == 200
    assert doc_json.json()["page_count"] == 2

    # Query API (4-paradigm auto + HippoRAG override) + QueryRunLog + Trace Detail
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
    assert q_data["verification"]["grounding_score"] == 1.0
    assert QueryRunLog.objects.count() == 1

    # History & Trace Detail APIs
    hist = client.get("/api/history")
    assert hist.status_code == 200
    trace_id = hist.json()["history"][0]["id"]
    trace_resp = client.get(f"/api/traces/{trace_id}")
    assert trace_resp.status_code == 200
    assert trace_resp.json()["grounding_score"] == 1.0

    # Graph Subgraph API
    sg_resp = client.get("/api/graph/subgraph?entity=Redis-Cluster-EU&hops=2")
    assert sg_resp.status_code == 200
    assert len(sg_resp.json()["nodes"]) >= 2

    # Upload API with collection isolation + IngestionJob tracking
    uploaded = SimpleUploadedFile(
        "smoke_notes.md",
        b"# Smoke Notes\n\n## 1. Service\nAlpha-Proxy routes to Beta-Worker.\n",
        content_type="text/markdown",
    )
    up_resp = client.post("/api/ingest/upload", {"file": uploaded, "collection": "alpha_space"})
    assert up_resp.status_code == 200
    assert IndexedDocument.objects.filter(doc_id="smoke_notes", collection="alpha_space").exists()

    jobs_resp = client.get("/api/jobs?status=completed&page=1&page_size=10")
    assert jobs_resp.status_code == 200
    assert jobs_resp.json()["total"] >= 1
    assert len(jobs_resp.json()["jobs"]) >= 1
    job_id = jobs_resp.json()["jobs"][0]["job_id"]
    assert client.get(f"/api/jobs/{job_id}").status_code == 200

    # Collection-scoped query finds Alpha-Proxy only in alpha_space
    scoped_hit = client.post(
        "/api/query",
        data=json.dumps({"query": "Where does Alpha-Proxy route?", "collection": "alpha_space"}),
        content_type="application/json",
    )
    assert scoped_hit.status_code == 200
    assert scoped_hit.json()["abstained"] is False

    scoped_miss = client.post(
        "/api/query",
        data=json.dumps({"query": "What does Beta-Worker do?", "collection": "default"}),
        content_type="application/json",
    )
    assert scoped_miss.status_code == 200
    assert all(c["doc_id"] != "smoke_notes" for c in scoped_miss.json()["citations"])
    assert scoped_miss.json()["abstained"] is True

    # Rendered PNG page image serving
    img_resp = client.get("/pages/q3_operations_report_p2.png")
    assert img_resp.status_code == 200

    # Reindex uploaded document and verify SHA256
    re_resp = client.post("/api/documents/smoke_notes/reindex")
    assert re_resp.status_code == 200
    assert len(re_resp.json()["content_sha256"]) == 64
    assert client.post("/api/documents/nonexistent_doc/reindex").status_code == 404

    # Delete uploaded document and verify cleanup
    del_resp = client.delete("/api/documents/smoke_notes")
    assert del_resp.status_code == 200
    assert not IndexedDocument.objects.filter(doc_id="smoke_notes").exists()
    assert client.delete("/api/documents/nonexistent_doc").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_django_async_ingestion_job_lifecycle(client) -> None:
    import time

    async_resp = client.post(
        "/api/ingest",
        data=json.dumps({"use_fixtures": True, "collection": "async_test", "async_mode": True}),
        content_type="application/json",
    )
    assert async_resp.status_code == 202
    async_job_id = async_resp.json()["job_id"]

    final_job = {}
    for _ in range(60):
        final_job = client.get(f"/api/jobs/{async_job_id}").json()
        if final_job["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)

    assert final_job["status"] == "completed"
    assert final_job["document_count"] == 4
    assert IndexedDocument.objects.filter(collection="async_test").count() == 4


@pytest.mark.django_db
def test_django_api_validation_errors(client) -> None:
    assert client.post("/api/query", data="{bad-json", content_type="application/json").status_code == 400
    assert (
        client.post(
            "/api/query",
            data=json.dumps({"query": "", "strategy": "auto"}),
            content_type="application/json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/query",
            data=json.dumps({"query": "test", "strategy": "unknown_strat"}),
            content_type="application/json",
        ).status_code
        == 400
    )
    assert client.post("/api/ingest", data=json.dumps({}), content_type="application/json").status_code == 400
    assert client.get("/api/history?limit=abc").status_code == 400
    assert client.get("/api/documents?page=abc").status_code == 400
    assert client.get("/api/graph/subgraph?hops=bad").status_code == 400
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
