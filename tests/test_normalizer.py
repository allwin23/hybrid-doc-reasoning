"""Tests for canonical entity alias normalization across spaces, dots, and hyphens."""

from pathlib import Path

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.normalizer import canonical_slug, entity_in_query


def test_canonical_slug_and_entity_matching() -> None:
    assert canonical_slug("SOC2-CC6.1") == "soc2-cc6-1"
    assert entity_in_query("SOC2-CC6.1", "Which team enforces SOC2 CC6.1?")
    assert entity_in_query("Auth-Token-Service", "How does Auth Token Service validate JWTs?")
    assert not entity_in_query("Vault-KMS", "How does Edge Router EU handle failover?")


def test_unhyphenated_entity_query_matches_graph_and_hippo(tmp_path: Path) -> None:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)

    resp = engine.query("Which team owns Vault KMS that enforces SOC2 CC6.1 for Auth Token Service?")
    assert not resp.abstained
    assert "SecOps-Governance-Team" in resp.answer
