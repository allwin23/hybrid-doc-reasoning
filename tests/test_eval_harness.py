"""Tests for the Baseline vs. Hybrid evaluation harness and report generation."""

import json
from pathlib import Path

from evals.runner import run_evaluation


def test_evaluation_harness_generates_json_and_markdown_reports(tmp_path: Path) -> None:
    out_dir = tmp_path / "eval_results"
    summary = run_evaluation(
        docs_dir=Path("fixtures/docs"),
        queries_path=Path("fixtures/benchmark_queries.json"),
        output_dir=out_dir,
        data_dir=tmp_path / "store",
        top_k=5,
    )

    json_report = out_dir / "latest_eval.json"
    md_report = out_dir / "latest_eval.md"
    assert json_report.exists()
    assert md_report.exists()

    parsed = json.loads(json_report.read_text(encoding="utf-8"))
    for key in ("baseline", "tree", "graph", "hippo", "visual", "hybrid"):
        assert key in parsed["overall"]
        assert parsed["overall"][key]["query_count"] == 18
    assert summary["overall"]["hybrid"]["citation_accuracy"] > summary["overall"]["baseline"]["citation_accuracy"]
    assert summary["abstention"]["hybrid"] >= 0.8
    assert summary["abstention"]["hybrid"] > summary["abstention"]["baseline"]
    assert "Single-Paradigm Ablation" in md_report.read_text(encoding="utf-8")
