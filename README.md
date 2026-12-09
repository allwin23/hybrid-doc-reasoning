# Hybrid Document Reasoning Engine (v1)

Unified structural, knowledge-graph, and visual-layout retrieval engine combining architectural patterns from three open-source retrieval systems:

1. **[VectifyAI/PageIndex](https://github.com/VectifyAI/PageIndex)** (`MIT`) — Hierarchical section tree construction and top-down beam navigation preserving `Section > Subsection` breadcrumbs without arbitrary flat chunking.
2. **[HKUDS/LightRAG](https://github.com/HKUDS/LightRAG)** (`MIT`) — Dual-level `NetworkX` knowledge graph traversal (`local` entity neighborhood + `global` multi-hop relational paths) across documents.
3. **[Microsoft/multi-modal-rag-with-colpali](https://github.com/microsoft/multi-modal-rag-with-colpali)** (`MIT`) — Page-level visual-layout retrieval over tables, charts, and multi-column callouts with late-interaction MaxSim scoring, bounding boxes (`bbox`), rendered page PNGs, and optional remote ColPali/Qdrant endpoint hooks.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the file-by-file design and [UPSTREAM_LICENSES.md](UPSTREAM_LICENSES.md) for upstream entrypoints, license attribution, and runtime gap notes.

---

## Why Hybrid Retrieval Beats Flat Chunk-and-Embed RAG

Standard chunk-and-embed RAG fails on enterprise technical documents for three distinct reasons:
- **Structural / hierarchical loss:** Flat sliding-window chunks sever headings from nested subsections.
- **Multi-hop entity disconnect:** Isolated chunks fail to connect causal or ownership chains spanning multiple pages or files (e.g., `INC-408 -> Redis-Cluster-EU -> Core-Data-Platform-Team`).
- **Visual / layout corruption:** Plain-text flattening scrambles 2D table row/column bindings, chart series, and multi-column callouts.

---

## Quickstart

### 1. Environment & Upstream Clones
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: clone the three upstream reference repositories into upstream/
./scripts/clone_upstreams.sh

cp .env.example .env
```

### 2. CLI Usage
```bash
# Ingest the multi-page fixture corpus
PYTHONPATH=src:. python -m retrieval_engine.engine ingest fixtures/docs

# Run an auto-routed query
PYTHONPATH=src:. python -m retrieval_engine.engine query \
  "From the Cluster Latency & Monthly Cost Matrix table, what was the observed p99 latency and monthly cost for ColQwen-Inference-GPU in Q3 2026?"

# Compare against flat-chunk baseline
PYTHONPATH=src:. python -m retrieval_engine.engine query \
  "Trace which team owns the session cache datastore whose memory saturation caused Incident INC-408 when Auth-Token-Service fell back to Postgres." \
  --strategy baseline
```

### 3. FastAPI Server & Inspection UI
```bash
PYTHONPATH=src:. uvicorn api.main:app --host 0.0.0.0 --port 8000
```
Open `http://127.0.0.1:8000/` for the interactive inspection workbench, or call:
- `GET /health`
- `POST /ingest` (`{"use_fixtures": true}` or `{"paths": [...]}`)
- `POST /ingest/upload` (multipart file upload: `.md`, `.json`, `.pdf`, `.txt`)
- `POST /query` (`{"query": "...", "strategy": "auto", "top_k": 5}`)
- `GET /eval/summary` (`?run=true` to re-run the benchmark suite)

---

## Measured Benchmark Results (`evals/results/latest_eval.md`)

Run locally against `fixtures/docs/` (4 multi-page documents, 9 pages, 6 visual regions, 42 graph nodes / 43 edges) and `fixtures/benchmark_queries.json` (15 queries across `single_hop`, `structural`, `multi_hop`, and `visual_layout` categories):

```bash
PYTHONPATH=src:. python evals/runner.py --top-k 5
```

| Metric | Baseline (Flat Chunk) | Hybrid (Tree + Graph + Visual) | Delta |
| --- | ---: | ---: | ---: |
| **Hit@5** | 1.000 | 1.000 | +0.000 |
| **Recall@5** | 1.000 | 1.000 | +0.000 |
| **Fact Coverage** | 0.444 | **0.967** | **+0.522** |
| **Citation / Grounding Accuracy** | 0.307 | **0.967** | **+0.660** |
| **p50 Latency (ms)** | 0.51 | 3.94 | +3.42 |
| **p95 Latency (ms)** | 0.61 | 4.93 | +4.32 |

Per-category Citation / Grounding Accuracy:
- `single_hop`: **1.000** vs `0.500` baseline
- `structural`: **1.000** vs `0.133` baseline
- `multi_hop`: **0.875** vs `0.000` baseline
- `visual_layout`: **1.000** vs `0.540` baseline

---

## Testing
```bash
.venv/bin/pytest -v
```
Covers multi-format ingestion, page PNG rendering, Tree/Graph/Visual adapters, QueryRouter & RRF fusion, evaluation report generation, and FastAPI integration endpoints.
