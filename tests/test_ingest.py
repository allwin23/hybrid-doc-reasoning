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


def _build_minimal_text_pdf(pages_lines: list[list[str]]) -> bytes:
    """Construct a valid minimal multi-page PDF with extractable text lines."""
    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    page_obj_ids = []
    next_id = 4
    page_entries: list[tuple[int, int, bytes]] = []
    for lines in pages_lines:
        stream_cmds = ["BT", "/F1 12 Tf", "50 750 Td"]
        for idx, ln in enumerate(lines):
            escaped = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if idx > 0:
                stream_cmds.append("0 -18 Td")
            stream_cmds.append(f"({escaped}) Tj")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1")
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_obj_ids.append(page_id)
        page_entries.append((page_id, content_id, stream_bytes))

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_ids)} >>".encode("latin-1"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for _page_id, content_id, stream_bytes in page_entries:
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode("latin-1")
        )
        objects.append(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream"
        )

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("latin-1"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(buf)


def test_ingest_pdf_extracts_pages_tree_and_table(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample_spec.pdf"
    pdf_path.write_bytes(
        _build_minimal_text_pdf(
            [
                [
                    "1. Control Plane",
                    "Edge-Gateway-EU depends on Redis-Session-Cache.",
                ],
                [
                    "2. Latency SLA Table",
                    "Region      Tier        p99",
                    "EU-Central  Production  85ms",
                ],
            ]
        )
    )
    doc = ingest_file(pdf_path, pages_dir=tmp_path / "pages")
    assert doc.doc_type == "pdf"
    assert doc.page_count == 2
    assert len(doc.tree) >= 2
    assert len(doc.visual_regions) == 1
    assert (tmp_path / "pages" / "sample_spec_p1.png").exists()
    assert (tmp_path / "pages" / "sample_spec_p2.png").exists()


def test_engine_persistence_roundtrip(tmp_path: Path) -> None:
    settings = Settings.from_env(data_dir=tmp_path / "store")
    engine = HybridRetrievalEngine(settings=settings, load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=True)
    assert settings.index_file.exists()

    reloaded = HybridRetrievalEngine(settings=settings, load_existing=True)
    assert reloaded.stats()["documents"] == 4
    assert reloaded.stats()["pages"] == 9


def test_ingest_sha256_skips_unchanged_and_reingests_on_change(tmp_path: Path) -> None:
    doc_file = tmp_path / "runbook.md"
    doc_file.write_text("# Runbook\n\nAlpha-Svc routes to Beta-DB.\n", encoding="utf-8")

    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    docs1 = engine.ingest_paths([doc_file], persist=False)
    ver1 = engine.cache.corpus_version
    assert docs1[0].content_sha256

    # Unchanged re-ingest should NOT bump corpus_version
    engine.ingest_paths([doc_file], persist=False)
    assert engine.cache.corpus_version == ver1

    # Modified file SHOULD re-ingest and invalidate cache version
    doc_file.write_text("# Runbook\n\nAlpha-Svc routes to Gamma-DB.\n", encoding="utf-8")
    docs2 = engine.ingest_paths([doc_file], persist=False)
    assert engine.cache.corpus_version > ver1
    assert docs2[0].content_sha256 != docs1[0].content_sha256
