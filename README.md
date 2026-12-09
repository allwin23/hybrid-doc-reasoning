# Hybrid Document Reasoning Engine (Django + 4-Paradigm Retrieval)

Unified structural, knowledge-graph, associative-PPR, and visual-layout document retrieval and reasoning product built on **Python + Django 6.1**, combining architectural patterns from four open-source retrieval repositories:

1. **[VectifyAI/PageIndex](https://github.com/VectifyAI/PageIndex)** (`MIT`) — Hierarchical section tree construction and top-down beam navigation preserving `Section > Subsection` breadcrumbs without arbitrary flat chunking.
2. **[HKUDS/LightRAG](https://github.com/HKUDS/LightRAG)** (`MIT`) — Dual-level `NetworkX` knowledge graph traversal (`local` entity neighborhood + `global` multi-hop relational paths) across documents.
3. **[OSU-NLP-Group/HippoRAG](https://github.com/OSU-NLP-Group/HippoRAG)** (`MIT`) — Hippocampal associative memory graph linking entities, OpenIE-style triples, and passages via hub-dampened Personalized PageRank (PPR).
4. **[Microsoft/multi-modal-rag-with-colpali](https://github.com/microsoft/multi-modal-rag-with-colpali)** (`MIT`) — Page-level visual-layout retrieval over tables, charts, and multi-column callouts with late-interaction MaxSim scoring, bounding boxes (`bbox`), rendered page PNGs, and optional remote ColPali/Qdrant endpoint hooks.

See [ARCHITECTURE.md](ARCHITECTURE.md), [UPSTREAM_LICENSES.md](UPSTREAM_LICENSES.md), [CHANGELOG.md](CHANGELOG.md), and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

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
python manage.py runserver 0.0.0.0:8000
```

### 2. Django Web UI & REST API
- **Workbench UI:** `/` (4-paradigm inspector, collection selector, SSE live streaming toggle, citation verification badge, upload, query history)
- **Corpus Explorer:** `/corpus/` & `/corpus/<doc_id>/` (search/filter/delete/inspect trees, KG edges, rendered pages)
- **Graph Explorer:** `/graph/` (interactive SVG subgraph + Mermaid flowchart export)
- **Visuals Gallery:** `/visuals/` (filterable tables, charts, and multi-column page previews)
- **Jobs Monitor & Trace Audit:** `/jobs/` & `/traces/<id>/` (with Helpful/Needs Work feedback)
- **REST Endpoints:**
  - `GET /health/live`, `GET /health/ready`, `GET /api/health`, `GET /api/schema`, `GET /api/metrics` (Prometheus)
  - `GET /api/documents`, `GET|DELETE /api/documents/<doc_id>`, `GET /api/documents/<doc_id>/tree`, `POST /api/documents/<doc_id>/reindex`
  - `POST /api/ingest` (`sync` & `async_mode`), `POST /api/ingest/upload` (`.md`, `.json`, `.pdf`, `.html`, `.txt`), `GET /api/jobs`, `GET /api/jobs/<job_id>`
  - `POST /api/query`, `GET /api/query/stream` (SSE), `POST /api/query/batch`
  - `GET /api/history`, `GET /api/history/export.csv`, `GET /api/traces/<id>`, `POST /api/traces/<id>/feedback`
  - `GET /api/collections`, `POST /api/collections/<name>/clear`, `GET /api/graph/subgraph`, `GET /api/graph/mermaid`, `GET /api/graph/entities`
  - `GET|POST /api/eval/summary`, `GET /api/eval/export.md`

### 3. Django Management Commands
```bash
python manage.py ingest_corpus fixtures/docs
python manage.py run_query "Which team owns Redis-Cluster-EU whose eviction triggered INC-408?" --strategy auto
python manage.py run_benchmark --top-k 5
python manage.py create_api_key prod-reader --collection default --rpm 120
python manage.py profile_engine --iterations 3
python manage.py export_corpus --output corpus_snapshot.json
```

---

## Measured Benchmark & Single-Paradigm Ablation (`evals/results/latest_eval.md`)

Run locally against 4 multi-page fixture documents (9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes), 18 benchmark queries (`single_hop`, `structural`, `multi_hop`, `visual_layout`), and 8 unanswerable abstention queries:

```bash
PYTHONPATH=src:. python evals/runner.py --top-k 5
```

| Strategy | Hit@5 | Recall@5 | Fact Coverage | Citation Accuracy | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` (Flat Chunk) | 1.000 | 1.000 | 0.426 | 0.289 | 0.81 | 0.88 |
| `tree` (PageIndex) | 0.667 | 0.611 | 0.722 | 0.678 | 1.37 | 1.48 |
| `graph` (LightRAG) | 0.611 | 0.611 | 0.597 | 0.540 | 2.87 | 4.15 |
| `hippo` (HippoRAG PPR) | 0.667 | 0.667 | 0.806 | 0.750 | 2.76 | 2.99 |
| `visual` (ColPali MaxSim) | 0.444 | 0.444 | 0.750 | 0.702 | 1.53 | 1.67 |
| **`hybrid` (Routed 4-Paradigm)** | **1.000** | **1.000** | **1.000** | **1.000** | **6.54** | **7.91** |

- **Unanswerable Abstention Accuracy (8 queries):** `0.875` (Hybrid) vs `0.000` (Baseline)
- **Citation Verifier Grounding Score:** `1.000` across all 18 benchmark queries

---

## Testing & Lint Verification
```bash
.venv/bin/ruff check src retrieval_web django_app evals tests api
.venv/bin/pytest -v
python manage.py check
```
