# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T16:45:24.939083+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes
- **Top-K:** `5` | **Total Queries:** `18`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (4-Paradigm) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.426 | 1.000 | +0.574 |
| Citation / Grounding Accuracy | 0.289 | 1.000 | +0.711 |
| p50 Latency (ms) | 0.91 | 7.23 | +6.32 |
| p95 Latency (ms) | 0.99 | 8.68 | +7.69 |
| Avg Estimated Tokens | 559.7 | 792.2 | +232.5 |
| Unanswerable Abstention Accuracy (8 queries) | 0.000 | 0.875 | +0.875 |

## Single-Paradigm Ablation

| Strategy | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 1.000 | 1.000 | 0.426 | 0.289 | 0.91 | 0.99 |
| `tree` | 0.667 | 0.611 | 0.722 | 0.678 | 1.51 | 1.65 |
| `graph` | 0.611 | 0.611 | 0.597 | 0.540 | 3.15 | 4.53 |
| `hippo` | 0.667 | 0.667 | 0.806 | 0.750 | 3.12 | 3.38 |
| `visual` | 0.444 | 0.444 | 0.750 | 0.702 | 1.66 | 1.76 |
| `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.23 | 8.68 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.90 | 1.03 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 8.05 | 9.32 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.87 | 0.93 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.89 | 7.28 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.417 | 0.250 | 0.92 | 0.95 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.35 | 8.10 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.750 | 0.450 | 0.92 | 0.97 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.73 | 7.27 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 7.33 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.97 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 6.89 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 7.03 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 6.17 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 8.17 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 9.52 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.05 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.54 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 7.97 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.35 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 7.01 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 7.16 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.33 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.45 |
| `q-16` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.62 |
| `q-17` | `visual_layout` | `hybrid` | 1.000 | 1.000 | 7.31 |
| `q-18` | `structural` | `structural` | 1.000 | 1.000 | 7.67 |
