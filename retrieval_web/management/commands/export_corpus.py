"""Management command to export the indexed corpus, KG summary, and benchmark metrics to JSON."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from retrieval_web.models import BenchmarkRun, IndexedDocument
from retrieval_web.services import get_engine


class Command(BaseCommand):
    help = "Export corpus documents, tree counts, KG stats, and latest benchmark summary as JSON."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--output", default="", help="Optional output file path")

    def handle(self, *args, **options) -> None:
        engine = get_engine()
        latest_bench = BenchmarkRun.objects.first()
        payload = {
            "stats": engine.stats(),
            "documents": list(
                IndexedDocument.objects.values(
                    "doc_id",
                    "collection",
                    "title",
                    "doc_type",
                    "content_sha256",
                    "page_count",
                    "tree_node_count",
                    "visual_region_count",
                    "entity_count",
                    "edge_count",
                )
            ),
            "latest_benchmark": latest_bench.summary_json.get("overall") if latest_bench else None,
        }
        serialized = json.dumps(payload, indent=2)
        out_path = options["output"]
        if out_path:
            Path(out_path).write_text(serialized, encoding="utf-8")
            self.stdout.write(json.dumps({"exported_to": out_path, "documents": len(payload["documents"])}))
        else:
            self.stdout.write(serialized)
