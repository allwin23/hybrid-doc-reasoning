# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T15:23:14.534204+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 42 graph nodes / 43 edges
- **Top-K:** `5` | **Total Queries:** `15`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (Tree + Graph + Visual) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.444 | 1.000 | +0.556 |
| Citation / Grounding Accuracy | 0.307 | 1.000 | +0.693 |
| p50 Latency (ms) | 1.19 | 7.91 | +6.72 |
| p95 Latency (ms) | 1.45 | 11.92 | +10.47 |
| Avg Estimated Tokens | 561.1 | 776.3 | +215.2 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 1.16 | 1.34 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 8.21 | 9.30 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 1.34 | 1.45 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 10.98 | 13.81 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.222 | 0.133 | 1.19 | 1.19 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.72 | 8.81 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.900 | 0.540 | 1.13 | 1.40 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.28 | 7.07 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 14.13 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 9.11 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 10.98 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 8.93 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 5.12 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 7.72 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 9.48 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.13 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.30 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 7.91 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.28 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 7.09 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.93 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.42 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.97 |
