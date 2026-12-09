"""Management command to prune orphan page PNGs and stale uploaded files."""

from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings as django_settings
from django.core.management.base import BaseCommand

from retrieval_web.models import DocumentPage
from retrieval_web.services import get_engine


class Command(BaseCommand):
    help = "Remove orphan page PNG thumbnails not referenced by any DocumentPage."

    def handle(self, *args, **options) -> None:
        get_engine()
        valid_images = set(DocumentPage.objects.values_list("image_filename", flat=True))
        pages_dir = Path(django_settings.DATA_DIR) / "pages"
        removed: list[str] = []
        if pages_dir.exists():
            for png in pages_dir.glob("*.png"):
                if png.name not in valid_images:
                    png.unlink()
                    removed.append(png.name)
        self.stdout.write(json.dumps({"removed_orphan_pages": removed, "count": len(removed)}, indent=2))
