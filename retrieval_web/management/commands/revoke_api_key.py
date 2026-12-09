"""Management command to revoke an existing WorkspaceAPIKey by prefix or name."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from retrieval_web.models import WorkspaceAPIKey


class Command(BaseCommand):
    help = "Revoke WorkspaceAPIKey entries matching a prefix or name."

    def add_arguments(self, parser) -> None:
        parser.add_argument("identifier", type=str, help="key_prefix or key name to revoke")

    def handle(self, *args, **options) -> None:
        ident = options["identifier"]
        updated = WorkspaceAPIKey.objects.filter(key_prefix=ident, is_active=True).update(is_active=False)
        if updated == 0:
            updated = WorkspaceAPIKey.objects.filter(name=ident, is_active=True).update(is_active=False)
        self.stdout.write(json.dumps({"revoked_count": updated, "identifier": ident}, indent=2))
