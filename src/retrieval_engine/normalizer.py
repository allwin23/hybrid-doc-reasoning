"""Canonical entity and query alias normalization for cross-format matching."""

from __future__ import annotations

import re

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_WS_RE = re.compile(r"\s+")


def canonical_slug(text: str) -> str:
    """Normalize hyphens, underscores, dots, and spaces into a single canonical slug."""
    return _NON_ALNUM_RE.sub("-", text.lower()).strip("-")


def normalize_query_spacing(text: str) -> str:
    """Collapse repeated whitespace while preserving casing and punctuation."""
    return _WS_RE.sub(" ", text).strip()


def entity_in_query(entity_name: str, query_text: str) -> bool:
    """Return True if an entity matches a query regardless of hyphen/space/dot formatting."""
    if not entity_name or not query_text:
        return False
    raw_ent = entity_name.lower().strip()
    raw_q = query_text.lower()
    if raw_ent in raw_q:
        return True
    slug_ent = canonical_slug(entity_name)
    slug_q = canonical_slug(query_text)
    if len(slug_ent) < 4:
        return False
    return f"-{slug_ent}-" in f"-{slug_q}-"
