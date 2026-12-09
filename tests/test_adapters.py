"""Tests for Tree (PageIndex), Graph (LightRAG), Visual (ColPali), and Baseline adapters."""

from pathlib import Path

from retrieval_engine.adapters.graph_adapter import extract_graph_from_text
from retrieval_engine.adapters.hippo_adapter import HippoRAGRetrieverAdapter
from retrieval_engine.adapters.tree_adapter import build_markdown_tree
from retrieval_engine.adapters.visual_adapter import format_region_snippet
from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import DocumentRecord, PageContent, VisualRegion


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


def test_graph_extracts_backticked_and_markdown_linked_entities() -> None:
    text = "The [`Ingress-Proxy-EU`](https://example.com) routes to `Session-Store-EU` during burst load."
    ents, edges = extract_graph_from_text("d1", 1, "s1", "Root", text)
    names = {e.name for e in ents}
    assert "Ingress-Proxy-EU" in names
    assert "Session-Store-EU" in names
    assert any(e.relation == "ROUTES_TO" for e in edges)


def test_tree_and_visual_handle_skipped_heading_levels_and_ragged_tables() -> None:
    tree = build_markdown_tree("doc", [(1, "# Root\nIntro\n#### Deep Leaf\nDetail\n## Sibling\nMore")])
    assert len(tree) == 1
    assert len(tree[0].children) == 2
    assert tree[0].children[0].breadcrumb == "Root > Deep Leaf"
    assert tree[0].children[1].breadcrumb == "Root > Sibling"

    ragged = VisualRegion(
        region_id="r1",
        doc_id="doc",
        page_number=1,
        region_type="table",
        title="Ragged Table",
        headers=["ColA", "ColB"],
        rows=[["OnlyOneCell"], ["A", "B", "Extra"]],
    )
    rendered = format_region_snippet(ragged)
    assert "OnlyOneCell" in rendered
    assert "A | B | Extra" in rendered


def test_hippo_adapter_handles_single_passage_zero_edge_corpus() -> None:
    doc = DocumentRecord(
        doc_id="solo",
        title="Solo Doc",
        source_path="solo.md",
        doc_type="markdown",
        page_count=1,
        pages=[PageContent(page_number=1, raw_text="Solo-Engine processes requests cleanly.")],
    )
    adapter = HippoRAGRetrieverAdapter()
    adapter.index([doc])
    hits = adapter.retrieve("How does Solo-Engine process requests?", top_k=3)
    assert len(hits) == 1
    assert hits[0].doc_id == "solo"
