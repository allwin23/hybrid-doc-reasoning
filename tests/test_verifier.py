"""Tests for citation verification and out-of-domain abstention guard."""

from pathlib import Path

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import Citation
from retrieval_engine.verifier import verify_citations


def test_verifier_passes_real_citations_and_catches_bad_ones(tmp_path: Path) -> None:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)

    resp = engine.query(
        "From the Cluster Latency & Monthly Cost Matrix table, what was ColQwen-Inference-GPU p99 latency?",
        strategy="auto",
    )
    assert resp.abstained is False
    assert resp.verification is not None
    assert resp.verification.grounding_score == 1.0
    assert resp.verification.verified_citations == resp.verification.total_citations

    # Inject a dangling marker and an invalid page citation
    bad_cit = Citation(
        citation_id="C9",
        doc_id="platform_architecture_spec",
        doc_title="Spec",
        page_number=999,
        excerpt="Fabricated claim not present on page 999.",
        strategy="tree",
    )
    summary = verify_citations("Claim [C9] and [C99]", [bad_cit], engine.documents)
    assert summary.verified_citations == 0
    assert "C99" in summary.dangling_markers
    assert summary.grounding_score == 0.0

    # Inject a fabricated graph_path edge on a valid page -> caught by graph_path_valid
    fake_edge_cit = Citation(
        citation_id="C1",
        doc_id="platform_architecture_spec",
        doc_title="Spec",
        page_number=1,
        graph_path=["Edge-Router-EU", "[OWNS]", "Nonexistent-Service"],
        excerpt="Edge-Router-EU routes traffic for European tenants.",
        strategy="graph",
    )
    edge_summary = verify_citations("Claim [C1]", [fake_edge_cit], engine.documents)
    assert edge_summary.items[0].graph_path_valid is False
    assert edge_summary.verified_citations == 0


def test_engine_abstains_on_completely_out_of_domain_query(tmp_path: Path) -> None:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)

    resp = engine.query("chocolate sourdough pancake baking temperature celsius", strategy="auto")
    assert resp.abstained is True
    assert resp.citations == []
    assert "abstained" in resp.answer.lower()
