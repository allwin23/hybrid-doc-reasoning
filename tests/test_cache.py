"""Tests for LRU/TTL query caching and corpus-version invalidation."""

import time
from pathlib import Path

from retrieval_engine.cache import QueryLRUCache
from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine


def test_lru_cache_eviction_and_ttl() -> None:
    cache = QueryLRUCache(max_size=2, ttl_sec=0.08)
    cache.put("q1", "auto", 5, None, {"ans": 1})
    cache.put("q2", "auto", 5, None, {"ans": 2})
    assert cache.get("q1", "auto", 5, None) == {"ans": 1}

    # q2 is now least recently used; adding q3 should evict q2
    cache.put("q3", "auto", 5, None, {"ans": 3})
    assert cache.get("q2", "auto", 5, None) is None
    assert cache.get("q1", "auto", 5, None) == {"ans": 1}
    assert cache.evictions == 1

    time.sleep(0.10)
    assert cache.get("q1", "auto", 5, None) is None


def test_engine_cache_hits_and_invalidates_on_corpus_change(tmp_path: Path) -> None:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)

    r1 = engine.query("Which database stores billing quotas?")
    assert r1.cache_hit is False

    r2 = engine.query("  Which database stores billing quotas? ")
    assert r2.cache_hit is True
    assert r2.answer == r1.answer

    # Deleting a document invalidates cached responses
    assert engine.delete_document("q3_operations_report", persist=False) is True
    r3 = engine.query("Which database stores billing quotas?")
    assert r3.cache_hit is False
    assert engine.stats()["cache"]["corpus_version"] >= 2
