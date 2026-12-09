"""Tests for HTML document ingestion, script stripping, table extraction, and upload."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from retrieval_engine.ingest import ingest_file
from retrieval_web.models import IndexedDocument
from retrieval_web.security import RATE_LIMITER
from retrieval_web.services import reset_engine_cache


def test_ingest_html_extracts_headings_tables_and_strips_scripts(tmp_path: Path) -> None:
    html_file = tmp_path / "service_catalog.html"
    html_file.write_text(
        """
        <html>
          <head><title>Service Catalog</title><script>var secret = 123;</script></head>
          <body>
            <h1>Core Services</h1>
            <p>Gateway-Edge routes to Auth-Service.</p>
            <table>
              <tr><th>Service</th><th>Owner</th><th>SLA</th></tr>
              <tr><td>Gateway-Edge</td><td>Traffic-Team</td><td>99.99%</td></tr>
              <tr><td>Auth-Service</td><td>Identity-Team</td><td>99.95%</td></tr>
            </table>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    doc = ingest_file(html_file, pages_dir=tmp_path / "pages")
    assert doc.doc_type == "html"
    assert doc.title == "Service Catalog"
    assert len(doc.tree) == 1
    assert len(doc.visual_regions) == 1
    assert doc.visual_regions[0].headers == ["Service", "Owner", "SLA"]
    assert "secret = 123" not in doc.pages[0].raw_text
    assert any(e.relation == "TABLE_LINK" for e in doc.edges)


@pytest.mark.django_db
def test_django_upload_supports_html(client, settings, tmp_path: Path, monkeypatch) -> None:
    settings.DATA_DIR = tmp_path / "html_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    RATE_LIMITER.clear()
    monkeypatch.setenv("REQUIRE_API_KEY", "false")

    uploaded = SimpleUploadedFile(
        "runbook.html",
        b"<html><title>HTML Runbook</title><body><h1>Failover</h1><p>Edge-EU depends on Redis-EU.</p></body></html>",
        content_type="text/html",
    )
    resp = client.post("/api/ingest/upload", {"file": uploaded})
    assert resp.status_code == 200
    assert IndexedDocument.objects.filter(doc_id="runbook", doc_type="html").exists()
