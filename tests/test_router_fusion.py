"""Tests for adaptive query routing, RRF fusion, and citation synthesis."""

from pathlib import Path

from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.fusion import build_citations, fuse_evidence, synthesize_answer
from retrieval_engine.models import Citation, EvidenceItem
from retrieval_engine.router import QueryRouter


def test_router_classifies_intents_and_overrides() -> None:
    router = QueryRouter()
    r_struct = router.route("Under which subsection is the Regional Failover Policy defined?")
    assert r_struct.query_intent == "structural"
    assert r_struct.weights["tree"] > r_struct.weights["visual"]

    r_hop = router.route("Trace which team owns the upstream service that depends on Redis-Cluster-EU")
    assert r_hop.query_intent == "multi_hop"
    assert r_hop.weights["graph"] > r_hop.weights["tree"]

    r_vis = router.route("Compare Q3 vs Q1 p99 latency and monthly cost in the table and chart")
    assert r_vis.query_intent == "visual_layout"
    assert r_vis.weights["visual"] > r_vis.weights["tree"]

    r_base = router.route("Any query", strategy_override="baseline")
    assert r_base.active_strategies == ["baseline"]

    r_causal = router.route("What triggered the root cause because of Redis saturation?")
    assert r_causal.query_intent == "multi_hop"
    r_arch = router.route("Summarize the architecture overview and outline")
    assert r_arch.query_intent == "structural"


def test_fusion_deduplicates_and_preserves_provenance() -> None:
    router = QueryRouter()
    routing = router.route("Compare table latency and service dependency", strategy_override="hybrid")
    ranked = {
        "tree": [
            EvidenceItem(
                evidence_id="t1",
                strategy="tree",
                doc_id="doc1",
                doc_title="Spec",
                page_number=2,
                section_id="sec-1",
                section_breadcrumb="1. Control Plane > 1.2 Auth",
                score=0.8,
                snippet="Auth-Token-Service validates JWTs.",
            )
        ],
        "graph": [
            EvidenceItem(
                evidence_id="g1",
                strategy="graph",
                doc_id="doc1",
                doc_title="Spec",
                page_number=2,
                section_id="sec-1",
                graph_path=["Auth-Token-Service", "[DEPENDS_ON]", "Redis-Cluster-EU"],
                score=0.85,
                snippet="Auth-Token-Service --[DEPENDS_ON]--> Redis-Cluster-EU",
            )
        ],
    }
    fused = fuse_evidence(ranked, routing=routing, top_k=5)
    assert len(fused) == 1
    assert fused[0].section_breadcrumb == "1. Control Plane > 1.2 Auth"
    assert fused[0].graph_path == ["Auth-Token-Service", "[DEPENDS_ON]", "Redis-Cluster-EU"]
    assert set(fused[0].metadata["contributing_strategies"]) == {"graph", "tree"}

    cits = build_citations(fused)
    assert cits[0].citation_id == "C1"
    assert cits[0].doc_id == "doc1"


def test_end_to_end_query_attaches_inline_citations(tmp_path: Path) -> None:
    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([Path("fixtures/docs")], persist=False)
    resp = engine.query(
        "From the Cluster Latency & Monthly Cost Matrix table, what was ColQwen-Inference-GPU p99 latency?",
        strategy="auto",
    )
    assert "[C1]" in resp.answer
    assert resp.citations
    assert resp.latency.total_ms > 0


def test_synthesize_answer_deduplicates_tagged_facts() -> None:
    cits = [
        Citation(
            citation_id="C1",
            doc_id="doc1",
            doc_title="Spec",
            page_number=1,
            section_breadcrumb="1.1 Auth",
            excerpt="[1.1 Auth] Auth-Token-Service validates JWT signatures.",
            strategy="tree",
        ),
        Citation(
            citation_id="C2",
            doc_id="doc1",
            doc_title="Spec",
            page_number=1,
            section_breadcrumb="1.1 Auth",
            excerpt="[HippoRAG PPR] Auth-Token-Service validates JWT signatures.",
            strategy="hippo",
        ),
    ]
    ans, _ = synthesize_answer("How are JWT signatures validated?", cits)
    assert ans.count("Auth-Token-Service validates JWT signatures.") == 1


def test_collection_scoping_isolates_retrieval(tmp_path: Path) -> None:
    sec_file = tmp_path / "sec_policy.md"
    sec_file.write_text("# Security\nVault-KMS rotates keys every 90 days.\n", encoding="utf-8")
    ops_file = tmp_path / "ops_note.md"
    ops_file.write_text("# Ops\nEdge-Router-EU routes EU traffic.\n", encoding="utf-8")

    engine = HybridRetrievalEngine(settings=Settings.from_env(data_dir=tmp_path / "store"), load_existing=False)
    engine.ingest_paths([sec_file], persist=False, collection="security")
    engine.ingest_paths([ops_file], persist=False, collection="operations")

    sec_resp = engine.query("How often does Vault-KMS rotate keys?", collection="security")
    assert not sec_resp.abstained
    assert all(c.doc_id == "sec_policy" for c in sec_resp.citations)

    cross_resp = engine.query("How often does Vault-KMS rotate keys?", collection="operations")
    assert cross_resp.abstained is True
