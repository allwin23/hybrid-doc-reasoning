# Changelog

## v0.2.0 — Django 6.1 Product + 4-Paradigm Retrieval & Verification
- Added **HippoRAG** Personalized PageRank associative memory adapter (`src/retrieval_engine/adapters/hippo_adapter.py`) using dependency-free NumPy power iteration.
- Built complete **Django 6.1** web application (`django_app/` + `retrieval_web/`) with ORM persistence, migrations (`0001`–`0005`), Django Admin, management commands (`ingest_corpus`, `run_query`, `run_benchmark`, `sync_index_db`, `create_api_key`, `revoke_api_key`, `profile_engine`, `cleanup_orphans`, `export_corpus`), and interactive HTML views (`/`, `/corpus/`, `/graph/`, `/visuals/`, `/jobs/`, `/traces/<id>/`).
- Added post-retrieval citation grounding verifier (`src/retrieval_engine/verifier.py`) checking page bounds, visual regions, excerpt overlap, dangling markers, and `graph_path` edges, plus out-of-domain abstention guard.
- Added multi-tenant `collection` scoping, SHA-256 content checksum dedup & `/reindex`, thread-safe LRU/TTL `QueryLRUCache`, canonical entity alias normalizer, `WorkspaceAPIKey` auth + sliding-window rate limiting (`429 Retry-After`), SSE `/api/query/stream`, batch `/api/query/batch`, `QueryFeedback`, Prometheus `/api/metrics`, `.html`/`.htm` ingestion, `RequestObservabilityMiddleware`, GitHub Actions CI, and Docker Compose.

## v0.1.0 — Core Hybrid Retrieval Engine
- Cloned and adapted `PageIndex` (Tree), `LightRAG` (Graph), and `multi-modal-rag-with-colpali` (Visual-Layout MaxSim).
- Implemented `QueryRouter`, weighted RRF `EvidenceFuser`, `BaselineChunkRetriever`, FastAPI server, and 15-query benchmark harness.
