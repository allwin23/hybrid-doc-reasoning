"""Integration tests verifying all registered Django Admin changelist views load cleanly."""

from __future__ import annotations

import pytest


@pytest.mark.django_db
@pytest.mark.parametrize(
    "model_slug",
    [
        "indexeddocument",
        "documentpage",
        "sectiontreenode",
        "knowledgeentity",
        "knowledgeedge",
        "visualregionrecord",
        "queryrunlog",
        "benchmarkrun",
        "ingestionjob",
        "workspaceapikey",
    ],
)
def test_django_admin_changelist_views_render(admin_client, model_slug: str) -> None:
    resp = admin_client.get(f"/admin/retrieval_web/{model_slug}/")
    assert resp.status_code == 200
