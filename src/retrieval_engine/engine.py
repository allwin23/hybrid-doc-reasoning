"""
Unified HybridRetrievalEngine orchestrator, corpus persistence, and CLI entrypoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from retrieval_engine.adapters import (
    BaselineChunkRetriever,
    GraphRetrieverAdapter,
    HippoRAGRetrieverAdapter,
    TreeRetrieverAdapter,
    VisualRetrieverAdapter,
)
from retrieval_engine.adapters.base import tokenize
from retrieval_engine.cache import QueryLRUCache
from retrieval_engine.config import Settings
from retrieval_engine.fusion import build_citations, fuse_evidence, synthesize_answer
from retrieval_engine.ingest import ingest_file
from retrieval_engine.models import (
    DocumentRecord,
    EvidenceItem,
    LatencyBreakdown,
    QueryResponse,
    StrategyName,
)
from retrieval_engine.router import QueryRouter
from retrieval_engine.verifier import verify_citations


class HybridRetrievalEngine:
    """Orchestrates document ingestion, 3-paradigm indexing, routing, fusion, and synthesis."""

    def __init__(self, settings: Settings | None = None, load_existing: bool = True) -> None:
        self.settings = settings or Settings.from_env()
        self.documents: dict[str, DocumentRecord] = {}
        self.tree_adapter = TreeRetrieverAdapter()
        self.graph_adapter = GraphRetrieverAdapter()
        self.hippo_adapter = HippoRAGRetrieverAdapter(damping=self.settings.hippo_damping)
        self.visual_adapter = VisualRetrieverAdapter(
            colpali_endpoint=self.settings.colpali_inference_endpoint,
            qdrant_endpoint=self.settings.qdrant_endpoint,
            qdrant_collection=self.settings.qdrant_collection_name,
        )
        self.baseline_adapter = BaselineChunkRetriever()
        self.router = QueryRouter()
        self.cache = QueryLRUCache(
            max_size=self.settings.query_cache_size,
            ttl_sec=self.settings.query_cache_ttl_sec,
        )

        if load_existing and self.settings.index_file.exists():
            self.load()

    def ingest_paths(
        self,
        paths: list[str | Path],
        persist: bool = True,
        collection: str = "default",
        force: bool = False,
    ) -> list[DocumentRecord]:
        """Ingest one or more files (or directories of docs), skipping unchanged SHA256 unless force=True."""
        resolved_files: list[Path] = []
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                for child in sorted(p.iterdir()):
                    if child.suffix.lower() in (".json", ".md", ".markdown", ".txt", ".pdf"):
                        resolved_files.append(child)
            elif p.is_file():
                resolved_files.append(p)
            else:
                raise FileNotFoundError(f"Ingestion path not found: {p}")

        target_collection = collection or "default"
        ingested: list[DocumentRecord] = []
        changed = False
        for fpath in resolved_files:
            sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            existing = next(
                (
                    d
                    for d in self.documents.values()
                    if d.source_path == str(fpath) and d.content_sha256 == sha and d.collection == target_collection
                ),
                None,
            )
            if not force and existing is not None:
                ingested.append(existing)
                continue
            doc = ingest_file(fpath, pages_dir=self.settings.pages_dir, collection=target_collection)
            self.documents[doc.doc_id] = doc
            ingested.append(doc)
            changed = True

        if changed:
            self.rebuild_indexes()
            if persist:
                self.save()
        return ingested

    def rebuild_indexes(self) -> None:
        docs = list(self.documents.values())
        self.tree_adapter.index(docs)
        self.graph_adapter.index(docs)
        self.hippo_adapter.index(docs)
        self.visual_adapter.index(docs)
        self.baseline_adapter.index(docs)
        self.cache.invalidate_all()

    def save(self) -> None:
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        payload = [doc.model_dump(mode="json") for doc in self.documents.values()]
        self.settings.index_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self) -> None:
        raw = json.loads(self.settings.index_file.read_text(encoding="utf-8"))
        self.documents = {item["doc_id"]: DocumentRecord.model_validate(item) for item in raw}
        self.rebuild_indexes()

    def delete_document(self, doc_id: str, persist: bool = True) -> bool:
        """Remove a document, delete its rendered page PNGs, and rebuild indexes."""
        doc = self.documents.pop(doc_id, None)
        if doc is None:
            return False
        for page in doc.pages:
            if page.image_path:
                img_path = Path(page.image_path)
                if img_path.exists():
                    img_path.unlink()
        self.rebuild_indexes()
        if persist:
            self.save()
        return True

    def clear(self) -> None:
        self.documents.clear()
        self.rebuild_indexes()
        if self.settings.index_file.exists():
            self.settings.index_file.unlink()

    def query(
        self,
        query_text: str,
        strategy: StrategyName = "auto",
        top_k: int = 5,
        collection: str | None = None,
        use_cache: bool = True,
    ) -> QueryResponse:
        t_start = time.perf_counter()

        if use_cache:
            cached = self.cache.get(query_text, strategy, top_k, collection)
            if cached is not None:
                cloned: QueryResponse = cached.model_copy(deep=True)
                cloned.cache_hit = True
                cloned.latency.total_ms = round((time.perf_counter() - t_start) * 1000.0, 3)
                return cloned

        # When collection filter is active, scope adapters strictly to matching documents
        if collection:
            scoped_docs = {
                doc_id: doc for doc_id, doc in self.documents.items() if doc.collection == collection
            }
            tree_ad, graph_ad, hippo_ad, visual_ad, base_ad = self._build_scoped_adapters(list(scoped_docs.values()))
        else:
            scoped_docs = self.documents
            tree_ad = self.tree_adapter
            graph_ad = self.graph_adapter
            hippo_ad = self.hippo_adapter
            visual_ad = self.visual_adapter
            base_ad = self.baseline_adapter

        t0 = time.perf_counter()
        routing = self.router.route(query_text, strategy_override=strategy)
        routing_ms = (time.perf_counter() - t0) * 1000.0

        ranked_lists: dict[str, list[EvidenceItem]] = {}
        tree_ms = graph_ms = hippo_ms = visual_ms = baseline_ms = 0.0

        if "baseline" in routing.active_strategies:
            tb = time.perf_counter()
            ranked_lists["baseline"] = base_ad.retrieve(query_text, top_k=top_k)
            baseline_ms = (time.perf_counter() - tb) * 1000.0
        else:
            if routing.weights.get("tree", 0.0) > 0:
                tt = time.perf_counter()
                ranked_lists["tree"] = tree_ad.retrieve(query_text, top_k=max(top_k, 5))
                tree_ms = (time.perf_counter() - tt) * 1000.0
            if routing.weights.get("graph", 0.0) > 0:
                tg = time.perf_counter()
                ranked_lists["graph"] = graph_ad.retrieve(query_text, top_k=max(top_k, 5))
                graph_ms = (time.perf_counter() - tg) * 1000.0
            if routing.weights.get("hippo", 0.0) > 0:
                th = time.perf_counter()
                ranked_lists["hippo"] = hippo_ad.retrieve(query_text, top_k=max(top_k, 5))
                hippo_ms = (time.perf_counter() - th) * 1000.0
            if routing.weights.get("visual", 0.0) > 0:
                tv = time.perf_counter()
                ranked_lists["visual"] = visual_ad.retrieve(query_text, top_k=max(top_k, 5))
                visual_ms = (time.perf_counter() - tv) * 1000.0

        tf = time.perf_counter()
        if "baseline" in routing.active_strategies:
            fused = ranked_lists["baseline"][:top_k]
        else:
            fused = fuse_evidence(ranked_lists, routing=routing, top_k=top_k, rrf_k=self.settings.rrf_k)
        fusion_ms = (time.perf_counter() - tf) * 1000.0

        ts = time.perf_counter()
        # Abstention guard: if no meaningful lexical/entity match exists in any top evidence, abstain cleanly
        q_toks = set(tokenize(query_text))
        abstained = False
        if not fused:
            abstained = True
        elif q_toks:
            top_text_toks: set[str] = set()
            for item in fused[:3]:
                top_text_toks.update(tokenize(item.snippet))
            max_raw = max(item.raw_score for item in fused[:3])
            if not (q_toks & top_text_toks) and max_raw < self.settings.abstain_min_raw_score:
                abstained = True

        if abstained:
            citations = []
            answer = (
                "Insufficient grounded evidence in the indexed corpus to answer this query reliably "
                "(abstained to prevent ungrounded claims)."
            )
            est_tokens = len(query_text.split()) + len(answer.split())
            verification = verify_citations(answer, citations, scoped_docs)
        else:
            citations = build_citations(fused, max_citations=top_k)
            answer, est_tokens = synthesize_answer(
                query=query_text,
                citations=citations,
                retrieval_mode=self.settings.retrieval_mode,
                openai_api_key=self.settings.openai_api_key,
                openai_base_url=self.settings.openai_base_url,
                openai_model=self.settings.openai_model,
            )
            verification = verify_citations(answer, citations, scoped_docs)
        synthesis_ms = (time.perf_counter() - ts) * 1000.0
        total_ms = (time.perf_counter() - t_start) * 1000.0

        tree_paths = list(
            dict.fromkeys(
                item.section_breadcrumb
                for item in ranked_lists.get("tree", [])[:3]
                if item.section_breadcrumb
            )
        )
        graph_paths = [
            item.graph_path
            for item in ranked_lists.get("graph", [])[:3]
            if item.graph_path
        ]
        hippo_paths = [
            item.graph_path
            for item in ranked_lists.get("hippo", [])[:3]
            if item.graph_path
        ]
        visual_hits = [
            {
                "region_id": item.visual_region_id,
                "doc_id": item.doc_id,
                "page_number": item.page_number,
                "bbox": item.bbox,
                "image_url": item.image_url,
                "score": item.score,
                "region_type": item.metadata.get("region_type"),
            }
            for item in ranked_lists.get("visual", [])[:3]
            if item.visual_region_id
        ]

        resp = QueryResponse(
            query=query_text,
            strategy_requested=strategy,
            routing=routing,
            answer=answer,
            citations=citations,
            evidence=fused,
            tree_paths=tree_paths,
            graph_paths=graph_paths,
            hippo_paths=hippo_paths,
            visual_hits=visual_hits,
            verification=verification,
            abstained=abstained,
            cache_hit=False,
            latency=LatencyBreakdown(
                routing_ms=round(routing_ms, 3),
                tree_ms=round(tree_ms, 3),
                graph_ms=round(graph_ms, 3),
                hippo_ms=round(hippo_ms, 3),
                visual_ms=round(visual_ms, 3),
                baseline_ms=round(baseline_ms, 3),
                fusion_ms=round(fusion_ms, 3),
                synthesis_ms=round(synthesis_ms, 3),
                total_ms=round(total_ms, 3),
            ),
            estimated_tokens=est_tokens,
        )
        if use_cache:
            self.cache.put(query_text, strategy, top_k, collection, resp)
        return resp

    def _build_scoped_adapters(
        self, docs: list[DocumentRecord]
    ) -> tuple[
        TreeRetrieverAdapter,
        GraphRetrieverAdapter,
        HippoRAGRetrieverAdapter,
        VisualRetrieverAdapter,
        BaselineChunkRetriever,
    ]:
        t = TreeRetrieverAdapter()
        g = GraphRetrieverAdapter()
        h = HippoRAGRetrieverAdapter(damping=self.settings.hippo_damping)
        v = VisualRetrieverAdapter(
            colpali_endpoint=self.settings.colpali_inference_endpoint,
            qdrant_endpoint=self.settings.qdrant_endpoint,
            qdrant_collection=self.settings.qdrant_collection_name,
        )
        b = BaselineChunkRetriever()
        for ad in (t, g, h, v, b):
            ad.index(docs)
        return t, g, h, v, b

    def stats(self) -> dict:
        collections = sorted({d.collection for d in self.documents.values()})
        return {
            "documents": len(self.documents),
            "collections": collections,
            "pages": sum(d.page_count for d in self.documents.values()),
            "visual_regions": sum(len(d.visual_regions) for d in self.documents.values()),
            "graph_nodes": self.graph_adapter.graph.number_of_nodes(),
            "graph_edges": self.graph_adapter.graph.number_of_edges(),
            "hippo_nodes": self.hippo_adapter.graph.number_of_nodes(),
            "hippo_edges": self.hippo_adapter.graph.number_of_edges(),
            "cache": self.cache.stats(),
            "mode": self.settings.retrieval_mode,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid Document Reasoning Engine CLI")
    parser.add_argument("--data-dir", default=None, help="Override DATA_DIR store path")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="Ingest documents or directories")
    p_ingest.add_argument("paths", nargs="+", help="Files or directories to ingest")
    p_ingest.add_argument("--collection", default="default", help="Target workspace collection")

    p_query = sub.add_parser("query", help="Run a retrieval query")
    p_query.add_argument("question", help="Question to answer")
    p_query.add_argument(
        "--strategy",
        default="auto",
        choices=["auto", "tree", "graph", "hippo", "visual", "hybrid", "baseline"],
    )
    p_query.add_argument("--top-k", type=int, default=5)
    p_query.add_argument("--collection", default=None, help="Restrict search to a workspace collection")

    sub.add_parser("stats", help="Print corpus index stats")

    args = parser.parse_args()
    settings = Settings.from_env(data_dir=args.data_dir)
    engine = HybridRetrievalEngine(settings=settings)

    if args.command == "ingest":
        docs = engine.ingest_paths(args.paths, collection=args.collection)
        print(json.dumps({"ingested": [d.doc_id for d in docs], "stats": engine.stats()}, indent=2))
    elif args.command == "query":
        resp = engine.query(args.question, strategy=args.strategy, top_k=args.top_k, collection=args.collection)
        print(resp.model_dump_json(indent=2))
    elif args.command == "stats":
        print(json.dumps(engine.stats(), indent=2))


if __name__ == "__main__":
    main()
