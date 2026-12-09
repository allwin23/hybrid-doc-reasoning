"""Tests for OpenAI-compatible LLM synthesis mode and deterministic fallback."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from retrieval_engine.fusion import synthesize_answer
from retrieval_engine.models import Citation


def _sample_citations() -> list[Citation]:
    return [
        Citation(
            citation_id="C1",
            doc_id="platform_architecture_spec",
            doc_title="Platform Spec",
            page_number=2,
            section_breadcrumb="2.2 Persistent Metadata Store",
            excerpt="Tenant config is stored in Postgres-Control-DB.",
            strategy="tree",
        )
    ]


def test_openai_compatible_synthesis_uses_remote_response_and_tokens() -> None:
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "Config lives in Postgres-Control-DB [C1]."}}],
        "usage": {"total_tokens": 142},
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp

    with patch("retrieval_engine.fusion.httpx.Client", return_value=mock_client):
        ans, tokens = synthesize_answer(
            "Where is tenant config stored?",
            _sample_citations(),
            retrieval_mode="openai_compatible",
            openai_api_key="sk-test",
        )
    assert ans == "Config lives in Postgres-Control-DB [C1]."
    assert tokens == 142


def test_openai_compatible_null_content_falls_back_cleanly() -> None:
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"choices": [{"message": {"content": None}}], "usage": None}
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp

    with patch("retrieval_engine.fusion.httpx.Client", return_value=mock_client):
        ans, tokens = synthesize_answer(
            "Where is tenant config stored?",
            _sample_citations(),
            retrieval_mode="openai_compatible",
            openai_api_key="sk-test",
        )
    assert "[C1]" in ans
    assert "Postgres-Control-DB" in ans
    assert tokens > 0
