# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T16:36:02.237247+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes
- **Top-K:** `5` | **Total Queries:** `18`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (4-Paradigm) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.426 | 1.000 | +0.574 |
| Citation / Grounding Accuracy | 0.289 | 1.000 | +0.711 |
| p50 Latency (ms) | 0.78 | 6.30 | +5.53 |
| p95 Latency (ms) | 0.85 | 7.68 | +6.83 |
| Avg Estimated Tokens | 559.7 | 792.2 | +232.5 |
| Unanswerable Abstention Accuracy (6 queries) | 0.000 | 0.833 | +0.833 |

## Single-Paradigm Ablation

| Strategy | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 1.000 | 1.000 | 0.426 | 0.289 | 0.78 | 0.85 |
| `tree` | 0.667 | 0.611 | 0.722 | 0.678 | 1.32 | 1.42 |
| `graph` | 0.611 | 0.611 | 0.597 | 0.540 | 2.83 | 4.02 |
| `hippo` | 0.667 | 0.667 | 0.806 | 0.750 | 2.78 | 3.00 |
| `visual` | 0.444 | 0.444 | 0.750 | 0.702 | 1.52 | 1.59 |
| `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.30 | 7.68 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.78 | 0.85 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.14 | 8.32 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.75 | 0.79 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.27 | 6.62 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.417 | 0.250 | 0.77 | 0.82 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.50 | 7.25 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.750 | 0.450 | 0.80 | 0.84 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.91 | 6.31 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 6.66 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.41 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 6.27 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 6.24 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 5.45 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 7.33 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.51 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.14 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.54 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 7.11 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.56 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.16 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.23 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.54 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.65 |
| `q-16` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 6.51 |
| `q-17` | `visual_layout` | `hybrid` | 1.000 | 1.000 | 6.33 |
| `q-18` | `structural` | `structural` | 1.000 | 1.000 | 6.77 |
