"""Management command to issue a scoped WorkspaceAPIKey."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from retrieval_web.models import WorkspaceAPIKey


class Command(BaseCommand):
    help = "Issue a new WorkspaceAPIKey and print the raw token once."

    def add_arguments(self, parser) -> None:
        parser.add_argument("name", type=str, help="Human-readable label for this API key")
        parser.add_argument("--collection", default="", help="Optional collection scope")
        parser.add_argument("--rpm", type=int, default=120, help="Requests per minute limit")

    def handle(self, *args, **options) -> None:
        obj, raw_key = WorkspaceAPIKey.issue_key(
            name=options["name"],
            collection_scope=options["collection"],
            rate_limit_rpm=options["rpm"],
        )
        self.stdout.write(
            json.dumps(
                {
                    "id": obj.id,
                    "name": obj.name,
                    "key_prefix": obj.key_prefix,
                    "collection_scope": obj.collection_scope,
                    "rate_limit_rpm": obj.rate_limit_rpm,
                    "api_key": raw_key,
                },
                indent=2,
            )
        )
