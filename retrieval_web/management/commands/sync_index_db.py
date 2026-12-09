"""Management command to reconcile corpus_index.json with Django ORM tables."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from retrieval_web.models import IndexedDocument
from retrieval_web.services import get_engine, sync_documents_to_db


class Command(BaseCommand):
    help = "Synchronize the on-disk HybridRetrievalEngine corpus index into Django ORM."

    def handle(self, *args, **options) -> None:
        engine = get_engine(force_reload=True)
        engine_ids = set(engine.documents.keys())
        IndexedDocument.objects.exclude(doc_id__in=engine_ids).delete()
        synced = sync_documents_to_db(list(engine.documents.values()))
        self.stdout.write(json.dumps({"synced_documents": synced, "stats": engine.stats()}, indent=2))
