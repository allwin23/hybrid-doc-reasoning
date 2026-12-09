"""Management command to ingest documents and sync them into Django ORM."""

from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings as django_settings
from django.core.management.base import BaseCommand

from retrieval_web.services import get_engine, ingest_and_sync


class Command(BaseCommand):
    help = "Ingest files or directories into the hybrid retrieval engine and sync Django ORM."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "paths",
            nargs="*",
            help="Paths to files or directories (defaults to fixtures/docs).",
        )

    def handle(self, *args, **options) -> None:
        raw_paths = options["paths"] or [str(Path(django_settings.BASE_DIR) / "fixtures" / "docs")]
        docs = ingest_and_sync(raw_paths)
        payload = {
            "ingested": [d.doc_id for d in docs],
            "stats": get_engine().stats(),
        }
        self.stdout.write(json.dumps(payload, indent=2))
