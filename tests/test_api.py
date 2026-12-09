"""Integration tests for FastAPI endpoints and rendered visual page serving."""

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app
from retrieval_engine.config import Settings


def test_fastapi_endpoints_end_to_end(tmp_path: Path) -> None:
    app = create_app(settings=Settings.from_env(data_dir=tmp_path / "store"))
    client = TestClient(app)

    # /health & /health/live
    health = client.get("/health")
    assert health.status_code == 200
    health_data = health.json()
    assert health_data["status"] == "ok"
    assert health_data["stats"]["documents"] == 4
    assert client.get("/health/live").status_code == 200

    # / (UI HTML)
    ui_resp = client.get("/")
    assert ui_resp.status_code == 200
    assert "Hybrid Document Reasoning Engine" in ui_resp.text

    # /query
    q_resp = client.post(
        "/query",
        json={
            "query": "In the Regional SLA Targets table, what is the EU-Central Production target p99 latency?",
            "strategy": "auto",
            "top_k": 5,
        },
    )
    assert q_resp.status_code == 200
    q_data = q_resp.json()
    assert q_data["routing"]["query_intent"] == "visual_layout"
    assert "85 ms" in q_data["answer"] or any("85 ms" in c["excerpt"] for c in q_data["citations"])
    assert q_data["visual_hits"]

    # Rendered page PNG serving
    img_url = q_data["visual_hits"][0]["image_url"]
    img_resp = client.get(img_url)
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/png"

    # /ingest upload
    md_bytes = b"# Uploaded Runbook\n\n## 1. Recovery\nRollback-Worker depends on Artifact-Registry.\n"
    up_resp = client.post(
        "/ingest/upload",
        files={"file": ("runbook.md", md_bytes, "text/markdown")},
    )
    assert up_resp.status_code == 200
    assert up_resp.json()["stats"]["documents"] == 5

    # /eval/summary
    ev_resp = client.get("/eval/summary")
    assert ev_resp.status_code == 200
    assert "overall" in ev_resp.json()

    # DELETE /documents/{doc_id}
    assert client.delete("/documents/runbook").status_code == 200
    assert client.delete("/documents/runbook").status_code == 404
