# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T14:58:37.207882+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 42 graph nodes / 43 edges
- **Top-K:** `5` | **Total Queries:** `15`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (Tree + Graph + Visual) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.444 | 0.967 | +0.522 |
| Citation / Grounding Accuracy | 0.307 | 0.967 | +0.660 |
| p50 Latency (ms) | 0.54 | 3.90 | +3.36 |
| p95 Latency (ms) | 0.62 | 5.26 | +4.64 |
| Avg Estimated Tokens | 561.1 | 722.0 | +160.9 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.55 | 0.64 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 0.875 | 0.875 | 4.75 | 6.01 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.54 | 0.60 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.86 | 4.00 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.222 | 0.133 | 0.55 | 0.57 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.64 | 4.67 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.900 | 0.540 | 0.46 | 0.51 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 3.57 | 4.13 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 4.01 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 2.81 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 3.86 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 3.64 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 2.52 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 4.79 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 0.500 | 6.22 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 4.85 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 4.66 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 4.18 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.57 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.19 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.31 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 2.85 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 3.90 |
