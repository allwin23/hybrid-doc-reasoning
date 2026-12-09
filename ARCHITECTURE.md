# Architecture Plan — Hybrid Document Reasoning Engine (v0.2)

## Problem Statement
Standard chunk-and-embed RAG fails on complex technical and enterprise documents for four distinct reasons:
1. **Structural / hierarchical loss:** Fixed-size chunks sever headings from tables and nested subsections (`PageIndex` tree solution).
2. **Multi-hop entity disconnect:** Isolated top-k passages miss cross-section and cross-document causal chains (`LightRAG` KG solution).
3. **Associative context dilution:** Keyword/chunk scoring misses multi-step associative propagation across shared entities (`HippoRAG` Personalized PageRank solution).
4. **Visual / layout corruption:** Naive OCR or plain-text flattening scrambles multi-column layouts, tables, and chart series (`ColPali` late-interaction MaxSim solution).

## Repository Layout
```text
hybrid-doc-reasoning/
├── manage.py                         # Django CLI entrypoint
├── django_app/                       # Django settings, root URLs, WSGI/ASGI, observability middleware
├── retrieval_web/                    # Django app (ORM, migrations 0001-0005, Admin, views, auth, templates, CLI commands)
├── src/retrieval_engine/             # Core 4-paradigm engine (adapters, router, fusion, verifier, cache, normalizer, ingest)
├── api/                              # Optional standalone FastAPI mirror
├── evals/                            # Reproducible ablation + abstention benchmark harness & results
├── fixtures/                         # Multi-page Markdown/JSON corpus + 18 benchmark & 8 abstention queries
├── tests/                            # 62+ unit & integration tests (pytest + pytest-django)
├── docs/DEPLOYMENT.md                # Operations & deployment guide
├── Dockerfile & docker-compose.yml   # Containerized Gunicorn deployment
└── .github/workflows/ci.yml          # Automated lint, Django check, pytest, and eval CI
```

## Request Lifecycle & Pipeline
1. **Middleware (`django_app/middleware.py`):** Assigns `X-Request-ID` and measures `X-Response-Time-Ms`.
2. **Auth & Rate Limiter (`retrieval_web/security.py`):** Validates `WorkspaceAPIKey`, enforces `collection_scope`, and tracks 60s sliding-window RPM (`429 Retry-After`).
3. **Cache & Scoping (`src/retrieval_engine/cache.py`, `engine.py`):** Checks versioned LRU/TTL cache (`(corpus_version, collection, strategy, top_k, query)`); isolates adapters per workspace `collection` when requested.
4. **Routing & 4-Paradigm Retrieval:** `QueryRouter` weights `tree`, `graph`, `hippo`, and `visual` adapters; `query_stream()` emits SSE events (`routing`, `adapter`, `fusion`, `verification`, `done`).
5. **Fusion, Abstention & Verification (`fusion.py`, `verifier.py`):** Weighted RRF combines hits, abstains on ungrounded out-of-domain queries, and verifies page bounds, visual regions, excerpt overlap, and `graph_path` edges.
6. **ORM Persistence (`retrieval_web/models.py`):** Records `QueryRunLog`, `QueryFeedback`, `IngestionJob`, and `BenchmarkRun` in SQLite/PostgreSQL.
