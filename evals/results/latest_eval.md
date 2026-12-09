# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T15:31:45.699773+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes
- **Top-K:** `5` | **Total Queries:** `15`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (4-Paradigm) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.444 | 1.000 | +0.556 |
| Citation / Grounding Accuracy | 0.307 | 1.000 | +0.693 |
| p50 Latency (ms) | 0.52 | 5.11 | +4.59 |
| p95 Latency (ms) | 0.64 | 6.63 | +5.99 |
| Avg Estimated Tokens | 561.1 | 763.1 | +202.0 |

## Single-Paradigm Ablation

| Strategy | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 1.000 | 1.000 | 0.444 | 0.307 | 0.52 | 0.64 |
| `tree` | 0.667 | 0.600 | 0.667 | 0.640 | 1.05 | 1.13 |
| `graph` | 0.667 | 0.667 | 0.606 | 0.563 | 2.21 | 3.61 |
| `hippo` | 0.667 | 0.667 | 0.767 | 0.727 | 1.61 | 1.78 |
| `visual` | 0.400 | 0.400 | 0.756 | 0.711 | 0.91 | 0.96 |
| `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.11 | 6.63 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 0.52 | 0.60 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.26 | 7.25 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.49 | 0.52 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.11 | 5.47 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.222 | 0.133 | 0.50 | 0.52 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 5.14 | 6.00 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.900 | 0.540 | 0.54 | 0.67 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 4.41 | 4.87 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.51 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 4.44 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 5.11 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 5.14 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 4.47 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 6.09 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.42 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 6.29 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 6.23 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 5.90 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.33 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.84 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.88 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.28 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 4.41 |
