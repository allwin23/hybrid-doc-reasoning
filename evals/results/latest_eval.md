# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T15:10:52.272047+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 42 graph nodes / 43 edges
- **Top-K:** `5` | **Total Queries:** `15`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (Tree + Graph + Visual) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.444 | 0.967 | +0.522 |
| Citation / Grounding Accuracy | 0.307 | 0.967 | +0.660 |
| p50 Latency (ms) | 0.51 | 3.94 | +3.42 |
| p95 Latency (ms) | 0.61 | 4.93 | +4.32 |
| Avg Estimated Tokens | 561.1 | 722.0 | +160.9 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.56 | 0.63 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 0.875 | 0.875 | 4.59 | 5.42 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.50 | 0.52 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.71 | 4.11 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.222 | 0.133 | 0.53 | 0.59 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.72 | 4.31 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.900 | 0.540 | 0.49 | 0.51 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.44 | 4.14 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 4.15 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 2.96 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 3.71 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 3.72 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 2.62 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 4.38 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 0.500 | 5.55 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 4.66 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 4.53 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 4.30 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.25 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.20 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.44 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.08 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.94 |
