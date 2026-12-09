# Architecture Plan — Hybrid Document Reasoning Engine (v1)

## Problem Statement
Standard chunk-and-embed RAG fails on complex technical and enterprise documents for three distinct reasons:
1. **Structural / hierarchical loss:** Fixed-size chunks sever headings from tables and nested subsections.
2. **Multi-hop entity disconnect:** Isolated top-k passages miss cross-section and cross-document causal or dependency chains.
3. **Visual / layout corruption:** Naive OCR or plain-text flattening scrambles multi-column layouts, tables, and chart series.

## File-by-File Architecture

```text
hybrid-doc-reasoning/
├── .env.example                          # Typed environment configuration (no secrets)
├── .gitignore                            # Excludes .venv, upstream/, runtime caches
├── LICENSE                               # Project MIT License
├── README.md                             # Portfolio documentation, CLI & API usage, real eval results
├── ARCHITECTURE.md                       # Design plan, data contracts, gap/integration notes
├── UPSTREAM_LICENSES.md                  # Attribution, licenses, entrypoints, runtime analysis
├── pyproject.toml                        # Package metadata, dependencies, pytest config
├── scripts/
│   └── clone_upstreams.sh                # Reproducible shallow clone of the 3 upstream repos
├── src/
│   └── retrieval_engine/
│       ├── __init__.py
│       ├── config.py                     # Settings & CLI/env configuration
│       ├── models.py                     # Typed Pydantic models (Document, TreeNode, GraphPath, VisualRegion, Citation, QueryResult)
│       ├── ingest.py                     # Unified multi-format ingestion (Markdown, PDF, JSON-structured docs) + page rendering
│       ├── adapters/
│       │   ├── __init__.py
│       │   ├── base.py                   # Common RetrieverAdapter protocol & BaselineChunkRetriever
│       │   ├── tree_adapter.py           # PageIndex-pattern hierarchical tree builder & beam navigator
│       │   ├── graph_adapter.py          # LightRAG-pattern NetworkX dual-level (local/global/hybrid) KG traversal
│       │   └── visual_adapter.py         # ColPali-pattern page-level MaxSim + layout/table/chart region grounder + optional remote ColPali/Qdrant client
│       ├── router.py                     # Intent & evidence signal classifier + adaptive strategy weighting
│       ├── fusion.py                     # Reciprocal Rank Fusion (RRF) + citation synthesis & verifiable grounding
│       └── engine.py                     # Unified HybridRetrievalEngine orchestrator & CLI entrypoint
├── api/
│   ├── __init__.py
│   └── main.py                           # FastAPI app (/health, /ingest, /query, /eval/summary, UI mount)
├── ui/
│   ├── index.html                        # Lightweight interactive inspection workbench
│   ├── styles.css                        # Clean dark-mode observability styling
│   └── app.js                            # Displays answer, citations, tree paths, graph hops, visual bbox/page cards, latency breakdown
├── fixtures/
│   ├── docs/                             # Realistic multi-page enterprise/technical corpus (architecture spec, financial/ops report, incident postmortem, security compliance matrix)
│   └── benchmark_queries.json            # Reproducible benchmark suite: single-hop, multi-hop, structural, and table/chart layout queries
├── evals/
│   ├── __init__.py
│   ├── runner.py                         # Reproducible Baseline vs. Hybrid benchmark runner (Hit@k, Recall@k, Citation Accuracy, p50/p95 latency, token proxy)
│   └── results/                          # Generated JSON & Markdown benchmark reports from real local runs
└── tests/
    ├── test_ingest.py
    ├── test_adapters.py
    ├── test_router_fusion.py
    ├── test_eval_harness.py
    └── test_api.py
```

## Integration & Fusion Design
1. **Ingestion (`ingest.py`):** Each ingested document produces three synchronized views anchored to a canonical `(doc_id, page_number, section_id)`:
   - **Tree Index:** Hierarchical sections with `node_id`, `level`, `breadcrumb`, `page_range`, and condensed summaries.
   - **Knowledge Graph:** Entities (`System`, `Service`, `Metric`, `Policy`, `Team`, `Component`, `Document`, `Table`) and directed typed relations (`DEPENDS_ON`, `MITIGATED_BY`, `REPORTED_IN`, `IMPACTS`, `OWNS`, `CONTAINS_METRIC`, etc.) with exact `(doc_id, page_number, section_id)` provenance.
   - **Visual Page & Region Index:** Page canvases (rendered PNGs saved under `data/store/pages/`), extracted visual blocks (`table`, `chart`, `callout`, `multi_column`) with normalized bounding boxes `[x0, y0, x1, y1]`, row/column tokens, and multi-vector late-interaction descriptors.
2. **Adaptive Router (`router.py`):** Analyzes query signals (structural cues like "section / appendix / overview / hierarchy", multi-hop relational cues like "which team owns / impact / across / trace / dependency", visual/tabular cues like "table / chart / Q3 / latency p99 / figure / comparison") and assigns dynamic strategy weights `(w_tree, w_graph, w_visual)` while supporting explicit strategy overrides (`auto`, `tree`, `graph`, `visual`, `hybrid`, `baseline`).
3. **Fusion & Citation Grounding (`fusion.py`):** Combines normalized adapter scores via weighted Reciprocal Rank Fusion (RRF), preserves graph hop paths and tree breadcrumbs, attaches verifiable `Citation` objects (`doc_id`, `page_number`, `section_breadcrumb`, `visual_region_id`, `bbox`, `graph_path`), and synthesizes a strictly grounded answer with inline `[C1]`, `[C2]` references.
