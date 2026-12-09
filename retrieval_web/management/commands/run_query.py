"""Management command to execute a query and log it into QueryRunLog."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from retrieval_web.services import execute_and_log_query


class Command(BaseCommand):
    help = "Run a retrieval query across Tree/Graph/HippoRAG/Visual adapters and persist trace."

    def add_arguments(self, parser) -> None:
        parser.add_argument("question", type=str, help="Question to answer")
        parser.add_argument(
            "--strategy",
            default="auto",
            choices=["auto", "tree", "graph", "hippo", "visual", "hybrid", "baseline"],
        )
        parser.add_argument("--top-k", type=int, default=5)

    def handle(self, *args, **options) -> None:
        resp = execute_and_log_query(
            query_text=options["question"],
            strategy=options["strategy"],
            top_k=options["top_k"],
        )
        self.stdout.write(resp.model_dump_json(indent=2))
