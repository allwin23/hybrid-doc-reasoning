"""Thread-safe LRU + TTL query cache with corpus-version automatic invalidation."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any

from retrieval_engine.normalizer import normalize_query_spacing


class QueryLRUCache:
    """Bounded LRU/TTL cache keyed by `(corpus_version, collection, strategy, top_k, query)`."""

    def __init__(self, max_size: int = 128, ttl_sec: float = 300.0) -> None:
        self.max_size = max_size
        self.ttl_sec = ttl_sec
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[int, str, str, int, str], tuple[float, Any]] = OrderedDict()
        self.corpus_version: int = 0
        self.hits: int = 0
        self.misses: int = 0
        self.evictions: int = 0

    def _make_key(
        self, query_text: str, strategy: str, top_k: int, collection: str | None
    ) -> tuple[int, str, str, int, str]:
        norm_q = normalize_query_spacing(query_text).lower()
        return (self.corpus_version, collection or "", strategy, top_k, norm_q)

    def get(self, query_text: str, strategy: str, top_k: int, collection: str | None) -> Any | None:
        if self.max_size <= 0:
            return None
        key = self._make_key(query_text, strategy, top_k, collection)
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.misses += 1
                return None
            expires_at, payload = entry
            if self.ttl_sec > 0 and now > expires_at:
                del self._entries[key]
                self.misses += 1
                return None
            self._entries.move_to_end(key)
            self.hits += 1
            return payload

    def put(self, query_text: str, strategy: str, top_k: int, collection: str | None, value: Any) -> None:
        if self.max_size <= 0:
            return
        key = self._make_key(query_text, strategy, top_k, collection)
        expires_at = time.monotonic() + self.ttl_sec if self.ttl_sec > 0 else float("inf")
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
            self._entries[key] = (expires_at, value)
            while len(self._entries) > self.max_size:
                self._entries.popitem(last=False)
                self.evictions += 1

    def invalidate_all(self) -> None:
        with self._lock:
            self.corpus_version += 1
            self._entries.clear()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            return {
                "size": len(self._entries),
                "max_size": self.max_size,
                "corpus_version": self.corpus_version,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "hit_rate": round(self.hits / total, 4) if total > 0 else 0.0,
            }
