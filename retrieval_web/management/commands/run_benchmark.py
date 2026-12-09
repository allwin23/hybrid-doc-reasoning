"""Management command to run Baseline vs Hybrid evaluation and save BenchmarkRun."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from retrieval_web.services import run_and_record_benchmark


class Command(BaseCommand):
    help = "Run Baseline vs Hybrid benchmark suite and record BenchmarkRun in Django ORM."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--top-k", type=int, default=5)

    def handle(self, *args, **options) -> None:
        summary = run_and_record_benchmark(top_k=options["top_k"])
        self.stdout.write(json.dumps(summary["overall"], indent=2))
