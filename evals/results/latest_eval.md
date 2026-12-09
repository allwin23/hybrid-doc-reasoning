# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T15:26:32.857550+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 42 graph nodes / 43 edges
- **Top-K:** `5` | **Total Queries:** `15`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (Tree + Graph + Visual) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.444 | 1.000 | +0.556 |
| Citation / Grounding Accuracy | 0.307 | 1.000 | +0.693 |
| p50 Latency (ms) | 0.57 | 5.63 | +5.05 |
| p95 Latency (ms) | 0.62 | 7.09 | +6.47 |
| Avg Estimated Tokens | 561.1 | 776.3 | +215.2 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.59 | 0.66 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.72 | 7.55 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.57 | 0.59 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.25 | 5.63 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.222 | 0.133 | 0.57 | 0.57 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.30 | 6.15 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.900 | 0.540 | 0.58 | 0.59 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.00 | 5.70 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.67 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 4.45 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.25 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 5.30 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 4.05 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 6.24 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.68 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 6.59 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 6.85 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 6.39 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.00 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.72 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.77 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.37 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.63 |
