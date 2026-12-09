"""Tests for Tree (PageIndex), Graph (LightRAG), Visual (ColPali), and Baseline adapters."""

from pathlib import Path

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine


def _build_fixture_engine(tmp_path: Path) -> HybridRetrievalEngine:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)
    return engine


def test_tree_adapter_preserves_hierarchical_breadcrumb(tmp_path: Path) -> None:
    engine = _build_fixture_engine(tmp_path)
    hits = engine.tree_adapter.retrieve(
        "Under the Regional Failover Policy section, what triggers automatic DNS drain?",
        top_k=3,
    )
    assert hits
    assert "Regional Failover Policy" in hits[0].section_breadcrumb
    assert ">" in hits[0].section_breadcrumb


def test_graph_adapter_discovers_multi_hop_path_across_entities(tmp_path: Path) -> None:
    engine = _build_fixture_engine(tmp_path)
    hits = engine.graph_adapter.retrieve(
        "Which team owns the key management system Vault-KMS enforcing SOC2-CC6.1 for Auth-Token-Service?",
        top_k=5,
    )
    assert hits
    assert any(len(h.graph_path) >= 3 for h in hits)
    combined = " ".join(h.snippet for h in hits)
    assert "SecOps-Governance-Team" in combined


def test_visual_adapter_retrieves_table_and_chart_with_bbox(tmp_path: Path) -> None:
    engine = _build_fixture_engine(tmp_path)
    table_hits = engine.visual_adapter.retrieve(
        "Cluster Latency & Monthly Cost Matrix observed p99 latency ColQwen-Inference-GPU",
        top_k=3,
    )
    assert table_hits
    assert table_hits[0].visual_region_id == "q3_ops-p2-table-1"
    assert table_hits[0].bbox is not None and len(table_hits[0].bbox) == 4
    assert "218 ms" in table_hits[0].snippet

    chart_hits = engine.visual_adapter.retrieve(
        "Quarterly Inference Throughput vs Tail Latency Trend chart Q1 Q3 cache hit ratio",
        top_k=3,
    )
    assert chart_hits
    assert chart_hits[0].visual_region_id == "q3_ops-p2-chart-1"
    assert "94.1" in chart_hits[0].snippet


def test_hippo_adapter_ranks_associative_passages_via_ppr(tmp_path: Path) -> None:
    engine = _build_fixture_engine(tmp_path)
    hits = engine.hippo_adapter.retrieve(
        "Which team owns Redis-Cluster-EU whose eviction triggered Incident INC-408?",
        top_k=4,
    )
    assert hits
    assert hits[0].strategy == "hippo"
    assert hits[0].metadata["ppr_score"] > 0
    combined = " ".join(h.snippet for h in hits)
    assert "Redis-Cluster-EU" in combined
    assert "Core-Data-Platform-Team" in combined
