# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine

- **Generated (UTC):** `2026-12-09T15:50:20.039448+00:00`
- **Corpus:** 4 documents, 9 pages, 6 visual regions, 45 graph nodes / 50 edges, 66 HippoRAG nodes
- **Top-K:** `5` | **Total Queries:** `18`

## Overall Comparison

| Metric | Baseline (Flat Chunk) | Hybrid (4-Paradigm) | Delta |
| --- | ---: | ---: | ---: |
| Hit@5 | 1.000 | 1.000 | +0.000 |
| Recall@5 | 1.000 | 1.000 | +0.000 |
| Fact Coverage | 0.426 | 1.000 | +0.574 |
| Citation / Grounding Accuracy | 0.289 | 1.000 | +0.711 |
| p50 Latency (ms) | 1.00 | 7.08 | +6.08 |
| p95 Latency (ms) | 1.09 | 8.75 | +7.66 |
| Avg Estimated Tokens | 559.7 | 792.2 | +232.5 |

## Single-Paradigm Ablation

| Strategy | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 1.000 | 1.000 | 0.426 | 0.289 | 1.00 | 1.09 |
| `tree` | 0.667 | 0.611 | 0.722 | 0.678 | 1.62 | 1.75 |
| `graph` | 0.611 | 0.611 | 0.597 | 0.540 | 3.47 | 5.04 |
| `hippo` | 0.667 | 0.667 | 0.806 | 0.750 | 2.79 | 3.03 |
| `visual` | 0.444 | 0.444 | 0.750 | 0.702 | 1.91 | 2.45 |
| `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.08 | 8.75 |

## Category Breakdown

| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `multi_hop` | `baseline` | 1.000 | 1.000 | 0.000 | 0.000 | 1.00 | 1.12 |
| `multi_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 8.16 | 9.40 |
| `single_hop` | `baseline` | 1.000 | 1.000 | 0.500 | 0.500 | 0.97 | 1.02 |
| `single_hop` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.10 | 7.45 |
| `structural` | `baseline` | 1.000 | 1.000 | 0.417 | 0.250 | 1.01 | 1.05 |
| `structural` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 7.17 | 8.11 |
| `visual_layout` | `baseline` | 1.000 | 1.000 | 0.750 | 0.450 | 1.01 | 1.07 |
| `visual_layout` | `hybrid` | 1.000 | 1.000 | 1.000 | 1.000 | 6.24 | 6.82 |

## Per-Query Hybrid Routing & Grounding

| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| `q-01` | `single_hop` | `hybrid` | 1.000 | 1.000 | 7.49 |
| `q-02` | `single_hop` | `hybrid` | 1.000 | 1.000 | 6.03 |
| `q-03` | `single_hop` | `hybrid` | 1.000 | 1.000 | 7.10 |
| `q-04` | `structural` | `structural` | 1.000 | 1.000 | 7.05 |
| `q-05` | `structural` | `structural` | 1.000 | 1.000 | 6.06 |
| `q-06` | `structural` | `structural` | 1.000 | 1.000 | 8.26 |
| `q-07` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 9.60 |
| `q-08` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.14 |
| `q-09` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 8.61 |
| `q-10` | `multi_hop` | `hybrid` | 1.000 | 1.000 | 8.16 |
| `q-11` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.07 |
| `q-12` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.40 |
| `q-13` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 6.55 |
| `q-14` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.84 |
| `q-15` | `visual_layout` | `visual_layout` | 1.000 | 1.000 | 5.96 |
| `q-16` | `multi_hop` | `multi_hop` | 1.000 | 1.000 | 7.36 |
| `q-17` | `visual_layout` | `hybrid` | 1.000 | 1.000 | 6.91 |
| `q-18` | `structural` | `structural` | 1.000 | 1.000 | 7.29 |
