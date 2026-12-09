# Hybrid Document Reasoning Engine (Django + 4-Paradigm Retrieval)

Unified structural, knowledge-graph, associative-PPR, and visual-layout document retrieval and reasoning product built on **Python + Django 6.1**, combining architectural patterns from four open-source retrieval repositories:

1. **[VectifyAI/PageIndex](https://github.com/VectifyAI/PageIndex)** (`MIT`) — Hierarchical section tree construction and top-down beam navigation preserving `Section > Subsection` breadcrumbs without arbitrary flat chunking.
2. **[HKUDS/LightRAG](https://github.com/HKUDS/LightRAG)** (`MIT`) — Dual-level `NetworkX` knowledge graph traversal (`local` entity neighborhood + `global` multi-hop relational paths) across documents.
3. **[OSU-NLP-Group/HippoRAG](https://github.com/OSU-NLP-Group/HippoRAG)** (`MIT`) — Hippocampal associative memory graph linking entities, OpenIE-style triples, and passages via hub-dampened Personalized PageRank (PPR).
4. **[Microsoft/multi-modal-rag-with-colpali](https://github.com/microsoft/multi-modal-rag-with-colpali)** (`MIT`) — Page-level visual-layout retrieval over tables, charts, and multi-column callouts with late-interaction MaxSim scoring, bounding boxes (`bbox`), rendered page PNGs, and optional remote ColPali/Qdrant endpoint hooks.

See [ARCHITECTURE.md](ARCHITECTURE.md) for module contracts and [UPSTREAM_LICENSES.md](UPSTREAM_LICENSES.md) for upstream entrypoints, licenses, and runtime gap notes.

---

## Quickstart (Django Product)

### 1. Environment & Upstream Clones
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: clone all four upstream reference repositories into upstream/
./scripts/clone_upstreams.sh

cp .env.example .env
python manage.py migrate
```

### 2. Django Web Workbench, Corpus Explorer & Admin
```bash
python manage.py runserver 0.0.0.0:8000
```
- **Workbench UI:** `http://127.0.0.1:8000/` (4-paradigm query inspector, collection selector, citation verification badge, routing weight bars, PPR trails, rendered page PNG cards, live upload, ORM query history)
- **Corpus Explorer:** `http://127.0.0.1:8000/corpus/` (search/filter by collection & format, inspect/delete ingested documents, section trees, KG edges, and rendered pages)
- **Graph Explorer:** `http://127.0.0.1:8000/graph/` (interactive SVG Knowledge Graph & multi-hop subgraph explorer)
- **Ingestion Jobs Monitor:** `http://127.0.0.1:8000/jobs/` (sync & background `IngestionJob` execution log)
- **Django Admin:** `http://127.0.0.1:8000/admin/`
- **REST JSON API:**
  - `GET /health/live` | `GET /health/ready` | `GET /api/health` | `GET /api/schema`
  - `GET /api/documents` (`?q=&collection=&doc_type=&page=&page_size=`) | `GET,DELETE /api/documents/<doc_id>`
  - `POST /api/ingest` (`collection`, `async_mode`) | `POST /api/ingest/upload`
  - `GET /api/jobs` | `GET /api/jobs/<job_id>`
  - `POST /api/query` (`strategy`, `collection`, returns `verification` & `abstained`)
  - `GET /api/history` | `GET /api/traces/<trace_id>`
  - `GET /api/graph/subgraph` (`?entity=&hops=`)
  - `GET,POST /api/eval/summary` (`?run=true` to re-run benchmark and record `BenchmarkRun`)

### 3. Django Management Commands
```bash
python manage.py ingest_corpus fixtures/docs
python manage.py run_query "Which team owns Redis-Cluster-EU whose eviction triggered INC-408?" --strategy auto
python manage.py run_benchmark --top-k 5
python manage.py sync_index_db
```

*(A standalone FastAPI wrapper is also available in `api/main.py` via `uvicorn api.main:app`.)*

---

## Measured Benchmark & Single-Paradigm Ablation (`evals/results/latest_eval.md`)

Run locally against 4 multi-page fixture documents (9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes) and 18 queries across `single_hop`, `structural`, `multi_hop`, and `visual_layout` categories:

```bash
PYTHONPATH=src:. python evals/runner.py --top-k 5
```

| Strategy | Hit@5 | Recall@5 | Fact Coverage | Citation Accuracy | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` (Flat Chunk) | 1.000 | 1.000 | 0.426 | 0.289 | 1.03 | 1.14 |
| `tree` (PageIndex) | 0.667 | 0.611 | 0.722 | 0.678 | 1.68 | 1.78 |
| `graph` (LightRAG) | 0.611 | 0.611 | 0.597 | 0.540 | 3.37 | 4.76 |
| `hippo` (HippoRAG PPR) | 0.667 | 0.667 | 0.806 | 0.750 | 2.81 | 3.04 |
| `visual` (ColPali MaxSim) | 0.444 | 0.444 | 0.750 | 0.702 | 1.88 | 1.94 |
| **`hybrid` (Routed 4-Paradigm)** | **1.000** | **1.000** | **1.000** | **1.000** | **6.99** | **8.79** |

---

## Testing & Lint Verification
```bash
.venv/bin/ruff check src retrieval_web django_app evals tests
.venv/bin/pytest -v
python manage.py check
```
