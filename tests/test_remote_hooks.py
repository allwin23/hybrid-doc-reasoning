"""Tests for optional remote ColPali/Qdrant HTTP delegation and graceful fallback."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from retrieval_engine.adapters.visual_adapter import VisualRetrieverAdapter
from retrieval_engine.ingest import ingest_file


def test_remote_colpali_boosts_matching_page_and_falls_back_on_malformed(tmp_path: Path) -> None:
    doc = ingest_file(Path("fixtures/docs/q3_operations_report.json"), pages_dir=tmp_path / "pages")
    adapter = VisualRetrieverAdapter(
        colpali_endpoint="http://colpali.local:8000",
        qdrant_endpoint="http://qdrant.local:6333",
    )
    adapter.index([doc])

    emb_resp = MagicMock()
    emb_resp.raise_for_status.return_value = None
    emb_resp.json.return_value = {"embeddings": [[[0.1, 0.2]]]}

    qdrant_resp = MagicMock()
    qdrant_resp.raise_for_status.return_value = None
    qdrant_resp.json.return_value = {
        "result": {
            "points": [
                {"score": 0.95, "payload": {"source": {"doc_id": "q3_operations_report", "page_number": 2}}},
                {"score": None, "payload": None},
            ]
        }
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.side_effect = [emb_resp, qdrant_resp]

    with patch("retrieval_engine.adapters.visual_adapter.httpx.Client", return_value=mock_client):
        hits = adapter.retrieve("ColQwen-Inference-GPU monthly cost", top_k=3)
    assert hits
    assert hits[0].doc_id == "q3_operations_report"

    # Empty embeddings should cleanly fall back to local MaxSim without crashing
    empty_emb = MagicMock()
    empty_emb.raise_for_status.return_value = None
    empty_emb.json.return_value = {"embeddings": []}
    mock_client2 = MagicMock()
    mock_client2.__enter__.return_value.post.return_value = empty_emb

    with patch("retrieval_engine.adapters.visual_adapter.httpx.Client", return_value=mock_client2):
        fallback_hits = adapter.retrieve("ColQwen-Inference-GPU monthly cost", top_k=3)
    assert fallback_hits
