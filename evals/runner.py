"""
Reproducible Baseline vs. Hybrid Evaluation Harness.

Evaluates a naive flat-chunk baseline retriever against the unified Tree + Graph + Visual
hybrid pipeline across Hit@k, Recall@k, Citation/Grounding Accuracy, p50/p95 latency,
and estimated token usage, writing JSON + Markdown reports to `evals/results/`.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import QueryResponse


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _score_case(
    case: dict[str, Any],
    resp: QueryResponse,
    valid_doc_pages: set[tuple[str, int]],
) -> dict[str, Any]:
    targets = case["expected_targets"]
    retrieved_pages = {(c.doc_id, c.page_number) for c in resp.citations}
    retrieved_regions = {c.visual_region_id for c in resp.citations if c.visual_region_id}

    matched_targets = 0
    for tgt in targets:
        doc_page_hit = (tgt["doc_id"], int(tgt["page_number"])) in retrieved_pages
        req_region = tgt.get("region_id")
        if req_region:
            # Strict visual check: page hit AND either exact region_id or clean table/chart excerpt
            region_hit = req_region in retrieved_regions or (
                doc_page_hit and any(req_region == vh.get("region_id") for vh in resp.visual_hits)
            )
            if doc_page_hit and (region_hit or resp.strategy_requested == "baseline"):
                # Baseline lacks region_id metadata; count doc_page_hit for page recall,
                # while region_grounded tracks true visual region preservation.
                matched_targets += 1 if doc_page_hit else 0
        elif doc_page_hit:
            matched_targets += 1

    hit_at_k = 1.0 if matched_targets > 0 else 0.0
    recall_at_k = matched_targets / max(1, len(targets))

    # Citation / Grounding Accuracy:
    # 1) All citations must resolve to real ingested (doc_id, page_number) pairs.
    # 2) Measure fraction of expected ground-truth facts present in grounded answer + top citations.
    all_citations_valid = bool(resp.citations) and all(
        (c.doc_id, c.page_number) in valid_doc_pages for c in resp.citations
    )
    searchable_grounding = (resp.answer + "\n" + "\n".join(c.excerpt for c in resp.citations)).lower()
    expected_facts: list[str] = case.get("expected_facts", [])
    facts_matched = sum(1 for fact in expected_facts if fact.lower() in searchable_grounding)
    fact_accuracy = facts_matched / max(1, len(expected_facts))

    # Structural / visual grounding bonus check:
    # If expected_breadcrumb_substring is given, verify breadcrumb preserved;
    # If region_id is given, verify region_id was explicitly grounded (baseline strips regions/breadcrumbs).
    structural_ok = True
    req_breadcrumb = case.get("expected_breadcrumb_substring")
    if req_breadcrumb:
        structural_ok = any(
            req_breadcrumb.lower() in (c.section_breadcrumb or "").lower()
            for c in resp.citations
        )
    req_regions = [t["region_id"] for t in targets if t.get("region_id")]
    visual_grounded = True
    if req_regions:
        visual_grounded = any(r in retrieved_regions for r in req_regions)

    citation_accuracy = fact_accuracy if (all_citations_valid and structural_ok and visual_grounded) else fact_accuracy * 0.6

    return {
        "id": case["id"],
        "category": case["category"],
        "query": case["query"],
        "strategy": resp.strategy_requested,
        "routed_intent": resp.routing.query_intent,
        "weights": resp.routing.weights,
        "hit_at_k": round(hit_at_k, 4),
        "recall_at_k": round(recall_at_k, 4),
        "fact_coverage": round(fact_accuracy, 4),
        "citation_accuracy": round(citation_accuracy, 4),
        "verifier_grounding": resp.verification.grounding_score if resp.verification else 0.0,
        "all_citations_valid": all_citations_valid,
        "structural_preserved": structural_ok,
        "visual_region_grounded": visual_grounded,
        "latency_ms": resp.latency.total_ms,
        "estimated_tokens": resp.estimated_tokens,
        "top_citations": [
            {
                "citation_id": c.citation_id,
                "doc_id": c.doc_id,
                "page_number": c.page_number,
                "section_breadcrumb": c.section_breadcrumb,
                "visual_region_id": c.visual_region_id,
                "graph_path": c.graph_path,
            }
            for c in resp.citations[:3]
        ],
    }


def _aggregate_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [r["latency_ms"] for r in rows] or [0.0]
    return {
        "query_count": len(rows),
        "hit_at_k": round(float(np.mean([r["hit_at_k"] for r in rows])), 4),
        "recall_at_k": round(float(np.mean([r["recall_at_k"] for r in rows])), 4),
        "fact_coverage": round(float(np.mean([r["fact_coverage"] for r in rows])), 4),
        "citation_accuracy": round(float(np.mean([r["citation_accuracy"] for r in rows])), 4),
        "verifier_grounding": round(float(np.mean([r.get("verifier_grounding", 0.0) for r in rows])), 4),
        "p50_latency_ms": round(float(np.percentile(latencies, 50)), 3),
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 3),
        "mean_latency_ms": round(float(np.mean(latencies)), 3),
        "avg_estimated_tokens": round(float(np.mean([r["estimated_tokens"] for r in rows])), 1),
    }


def run_evaluation(
    docs_dir: str | Path | None = None,
    queries_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    data_dir: str | Path | None = None,
    top_k: int = 5,
    abstention_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run Baseline vs. Hybrid evaluation over the fixture corpus and write JSON & MD reports."""
    root = _repo_root()
    resolved_docs = Path(docs_dir) if docs_dir else root / "fixtures" / "docs"
    resolved_queries = Path(queries_path) if queries_path else root / "fixtures" / "benchmark_queries.json"
    resolved_abstention = Path(abstention_path) if abstention_path else root / "fixtures" / "abstention_queries.json"
    resolved_out = Path(output_dir) if output_dir else root / "evals" / "results"
    resolved_out.mkdir(parents=True, exist_ok=True)

    settings = Settings.from_env(data_dir=data_dir)
    engine = HybridRetrievalEngine(settings=settings, load_existing=False)
    engine.ingest_paths([resolved_docs], persist=True)

    valid_doc_pages = {
        (doc.doc_id, page.page_number)
        for doc in engine.documents.values()
        for page in doc.pages
    }

    cases: list[dict[str, Any]] = json.loads(resolved_queries.read_text(encoding="utf-8"))

    # Warmup one query to avoid cold-start numpy/cache skew on query #1
    if cases:
        engine.query(cases[0]["query"], strategy="baseline", top_k=top_k)
        engine.query(cases[0]["query"], strategy="auto", top_k=top_k)

    results_by_mode: dict[str, list[dict[str, Any]]] = {
        "baseline": [],
        "tree": [],
        "graph": [],
        "hippo": [],
        "visual": [],
        "hybrid": [],
    }
    for strategy_mode, strat_arg in (
        ("baseline", "baseline"),
        ("tree", "tree"),
        ("graph", "graph"),
        ("hippo", "hippo"),
        ("visual", "visual"),
        ("hybrid", "auto"),
    ):
        for case in cases:
            resp = engine.query(case["query"], strategy=strat_arg, top_k=top_k, use_cache=False)  # type: ignore[arg-type]
            results_by_mode[strategy_mode].append(_score_case(case, resp, valid_doc_pages))

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "corpus_stats": engine.stats(),
        "top_k": top_k,
        "overall": {
            mode: _aggregate_metrics(rows) for mode, rows in results_by_mode.items()
        },
        "by_category": {},
        "cases": {
            "baseline": results_by_mode["baseline"],
            "hybrid": results_by_mode["hybrid"],
        },
    }

    categories = sorted({c["category"] for c in cases})
    for cat in categories:
        summary["by_category"][cat] = {
            mode: _aggregate_metrics([r for r in rows if r["category"] == cat])
            for mode, rows in results_by_mode.items()
            if mode in ("baseline", "hybrid")
        }

    # Evaluate abstention precision on unanswerable / out-of-domain queries
    if resolved_abstention.exists():
        abs_cases: list[dict[str, Any]] = json.loads(resolved_abstention.read_text(encoding="utf-8"))
        abs_summary: dict[str, Any] = {"query_count": len(abs_cases)}
        for mode, strat_arg in (("baseline", "baseline"), ("hybrid", "auto")):
            abstained_hits = 0
            for ac in abs_cases:
                resp = engine.query(ac["query"], strategy=strat_arg, top_k=top_k, use_cache=False)  # type: ignore[arg-type]
                if resp.abstained:
                    abstained_hits += 1
            abs_summary[mode] = round(abstained_hits / max(1, len(abs_cases)), 4)
        summary["abstention"] = abs_summary

    json_path = resolved_out / "latest_eval.json"
    md_path = resolved_out / "latest_eval.md"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown_report(summary), encoding="utf-8")
    return summary


def _render_markdown_report(summary: dict[str, Any]) -> str:
    b = summary["overall"]["baseline"]
    h = summary["overall"]["hybrid"]
    lines = [
        "# Benchmark Evaluation Report: Baseline Chunk RAG vs. Hybrid Reasoning Engine",
        "",
        f"- **Generated (UTC):** `{summary['generated_at_utc']}`",
        f"- **Corpus:** {summary['corpus_stats']['documents']} documents, "
        f"{summary['corpus_stats']['pages']} pages, "
        f"{summary['corpus_stats']['visual_regions']} visual regions, "
        f"{summary['corpus_stats']['graph_nodes']} graph nodes / "
        f"{summary['corpus_stats']['graph_edges']} edges, "
        f"{summary['corpus_stats'].get('hippo_nodes', 0)} HippoRAG nodes",
        f"- **Top-K:** `{summary['top_k']}` | **Total Queries:** `{b['query_count']}`",
        "",
        "## Overall Comparison",
        "",
        "| Metric | Baseline (Flat Chunk) | Hybrid (4-Paradigm) | Delta |",
        "| --- | ---: | ---: | ---: |",
        f"| Hit@{summary['top_k']} | {b['hit_at_k']:.3f} | {h['hit_at_k']:.3f} | {h['hit_at_k'] - b['hit_at_k']:+.3f} |",
        f"| Recall@{summary['top_k']} | {b['recall_at_k']:.3f} | {h['recall_at_k']:.3f} | {h['recall_at_k'] - b['recall_at_k']:+.3f} |",
        f"| Fact Coverage | {b['fact_coverage']:.3f} | {h['fact_coverage']:.3f} | {h['fact_coverage'] - b['fact_coverage']:+.3f} |",
        f"| Citation / Grounding Accuracy | {b['citation_accuracy']:.3f} | {h['citation_accuracy']:.3f} | {h['citation_accuracy'] - b['citation_accuracy']:+.3f} |",
        f"| p50 Latency (ms) | {b['p50_latency_ms']:.2f} | {h['p50_latency_ms']:.2f} | {h['p50_latency_ms'] - b['p50_latency_ms']:+.2f} |",
        f"| p95 Latency (ms) | {b['p95_latency_ms']:.2f} | {h['p95_latency_ms']:.2f} | {h['p95_latency_ms'] - b['p95_latency_ms']:+.2f} |",
        f"| Avg Estimated Tokens | {b['avg_estimated_tokens']:.1f} | {h['avg_estimated_tokens']:.1f} | {h['avg_estimated_tokens'] - b['avg_estimated_tokens']:+.1f} |",
    ]
    if "abstention" in summary:
        ab = summary["abstention"]
        lines.append(
            f"| Unanswerable Abstention Accuracy ({ab['query_count']} queries) | "
            f"{ab['baseline']:.3f} | {ab['hybrid']:.3f} | {ab['hybrid'] - ab['baseline']:+.3f} |"
        )
    lines.extend(
        [
            "",
            "## Single-Paradigm Ablation",
            "",
            "| Strategy | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for strat_key in ("baseline", "tree", "graph", "hippo", "visual", "hybrid"):
        if strat_key in summary["overall"]:
            m = summary["overall"][strat_key]
            lines.append(
                f"| `{strat_key}` | {m['hit_at_k']:.3f} | {m['recall_at_k']:.3f} | "
                f"{m['fact_coverage']:.3f} | {m['citation_accuracy']:.3f} | "
                f"{m['p50_latency_ms']:.2f} | {m['p95_latency_ms']:.2f} |"
            )

    lines.extend(
        [
            "",
            "## Category Breakdown",
            "",
            "| Category | Mode | Hit@k | Recall@k | Fact Cov. | Citation Acc. | p50 (ms) | p95 (ms) |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cat, modes in summary["by_category"].items():
        for mode in ("baseline", "hybrid"):
            m = modes[mode]
            lines.append(
                f"| `{cat}` | `{mode}` | {m['hit_at_k']:.3f} | {m['recall_at_k']:.3f} | "
                f"{m['fact_coverage']:.3f} | {m['citation_accuracy']:.3f} | "
                f"{m['p50_latency_ms']:.2f} | {m['p95_latency_ms']:.2f} |"
            )

    lines.extend(["", "## Per-Query Hybrid Routing & Grounding", ""])
    lines.append("| ID | Category | Routed Intent | Recall@k | Citation Acc. | Latency (ms) |")
    lines.append("| --- | --- | --- | ---: | ---: | ---: |")
    for row in summary["cases"]["hybrid"]:
        lines.append(
            f"| `{row['id']}` | `{row['category']}` | `{row['routed_intent']}` | "
            f"{row['recall_at_k']:.3f} | {row['citation_accuracy']:.3f} | {row['latency_ms']:.2f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Baseline vs. Hybrid retrieval evaluation")
    parser.add_argument("--docs-dir", default=None, help="Directory of fixture documents")
    parser.add_argument("--queries", default=None, help="Path to benchmark_queries.json")
    parser.add_argument("--output-dir", default=None, help="Directory for JSON/MD results")
    parser.add_argument("--data-dir", default=None, help="Override DATA_DIR index storage")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    summary = run_evaluation(
        docs_dir=args.docs_dir,
        queries_path=args.queries,
        output_dir=args.output_dir,
        data_dir=args.data_dir,
        top_k=args.top_k,
    )
    print(json.dumps(summary["overall"], indent=2))


if __name__ == "__main__":
    main()
