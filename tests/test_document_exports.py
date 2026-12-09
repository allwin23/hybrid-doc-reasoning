"""Tests for nested PageIndex tree JSON export and Mermaid KG export APIs."""

from __future__ import annotations

from pathlib import Path

import pytest

from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_doc_export_env(settings, tmp_path: Path, monkeypatch):
    settings.DATA_DIR = tmp_path / "doc_export_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")
    yield
    RATE_LIMITER.clear()
    reset_engine_cache()


@pytest.mark.django_db
def test_document_tree_json_and_mermaid_graph_exports(client) -> None:
    tree_resp = client.get("/api/documents/platform_architecture_spec/tree")
    assert tree_resp.status_code == 200
    tree_data = tree_resp.json()
    assert tree_data["doc_id"] == "platform_architecture_spec"
    assert len(tree_data["tree"]) >= 1
    assert "children" in tree_data["tree"][0]
    assert client.get("/api/documents/missing_doc/tree").status_code == 404

    mermaid_resp = client.get("/api/graph/mermaid?entity=Redis-Cluster-EU&hops=2")
    assert mermaid_resp.status_code == 200
    body = mermaid_resp.content.decode("utf-8")
    assert body.startswith("flowchart LR")
    assert "-->" in body
    assert client.get("/api/graph/mermaid?hops=invalid").status_code == 400
