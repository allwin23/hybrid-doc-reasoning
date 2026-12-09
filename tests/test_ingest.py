"""Tests for multi-format document ingestion, page rendering, and persistence."""

from pathlib import Path

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.ingest import ingest_file


def test_ingest_markdown_builds_tree_visuals_graph_and_images(tmp_path: Path) -> None:
    pages_dir = tmp_path / "pages"
    doc = ingest_file(
        Path("fixtures/docs/platform_architecture_spec.md"),
        pages_dir=pages_dir,
    )

    assert doc.doc_id == "platform_architecture_spec"
    assert doc.page_count == 3
    assert len(doc.tree) >= 1
    assert len(doc.visual_regions) == 1
    assert doc.visual_regions[0].region_type == "table"
    assert len(doc.entities) > 0
    assert len(doc.edges) > 0

    for page_num in (1, 2, 3):
        assert (pages_dir / f"platform_architecture_spec_p{page_num}.png").exists()


def test_ingest_structured_json_preserves_tables_and_charts(tmp_path: Path) -> None:
    doc = ingest_file(
        Path("fixtures/docs/q3_operations_report.json"),
        pages_dir=tmp_path / "pages",
    )
    assert doc.doc_id == "q3_operations_report"
    assert doc.page_count == 2
    region_types = {r.region_type for r in doc.visual_regions}
    assert {"multi_column", "table", "chart"}.issubset(region_types)


def test_ingest_extracts_table_row_graph_edges(tmp_path: Path) -> None:
    doc = ingest_file(
        Path("fixtures/docs/security_compliance_matrix.json"),
        pages_dir=tmp_path / "pages",
    )
    table_edges = [(e.source, e.relation, e.target) for e in doc.edges if e.relation == "TABLE_LINK"]
    assert ("SOC2-CC7.2", "TABLE_LINK", "Sentinel-Watchdog") in table_edges


def test_engine_persistence_roundtrip(tmp_path: Path) -> None:
    settings = Settings.from_env(data_dir=tmp_path / "store")
    engine = HybridRetrievalEngine(settings=settings, load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=True)
    assert settings.index_file.exists()

    reloaded = HybridRetrievalEngine(settings=settings, load_existing=True)
    assert reloaded.stats()["documents"] == 4
    assert reloaded.stats()["pages"] == 9
