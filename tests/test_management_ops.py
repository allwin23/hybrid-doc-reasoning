"""Tests for profile_engine and cleanup_orphans Django management commands."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from retrieval_web.services import reset_engine_cache


@pytest.fixture(autouse=True)
def _isolated_ops_env(settings, tmp_path: Path):
    settings.DATA_DIR = tmp_path / "ops_store"
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    reset_engine_cache()
    yield
    reset_engine_cache()


@pytest.mark.django_db
def test_profile_engine_and_cleanup_orphans_commands(settings) -> None:
    prof_out = StringIO()
    call_command("profile_engine", "--iterations", "1", stdout=prof_out)
    prof = json.loads(prof_out.getvalue())
    assert prof["runs"] == 3
    assert prof["p50_ms"] > 0

    orphan_png = Path(settings.DATA_DIR) / "pages" / "stale_orphan_p99.png"
    orphan_png.write_bytes(b"fake-png")

    clean_out = StringIO()
    call_command("cleanup_orphans", stdout=clean_out)
    cleaned = json.loads(clean_out.getvalue())
    assert "stale_orphan_p99.png" in cleaned["removed_orphan_pages"]
    assert not orphan_png.exists()


@pytest.mark.django_db
def test_export_corpus_and_sync_index_db_commands(tmp_path: Path) -> None:
    sync_out = StringIO()
    call_command("sync_index_db", stdout=sync_out)
    assert json.loads(sync_out.getvalue())["synced_documents"] == 4

    out_file = tmp_path / "corpus_export.json"
    exp_out = StringIO()
    call_command("export_corpus", "--output", str(out_file), stdout=exp_out)
    assert json.loads(exp_out.getvalue())["documents"] == 4
    exported = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(exported["documents"]) == 4
    assert exported["stats"]["documents"] == 4
