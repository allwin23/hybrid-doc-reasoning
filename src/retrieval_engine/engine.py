"""
Unified HybridRetrievalEngine orchestrator, corpus persistence, and CLI entrypoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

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
                    if child.suffix.lower() in (".json", ".md", ".markdown", ".txt", ".pdf", ".html", ".htm"):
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

    def _resolve_adapters(self, collection: str | None) -> tuple[dict[str, DocumentRecord], dict[str, Any]]:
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
        return scoped_docs, {
            "tree": tree_ad,
            "graph": graph_ad,
            "hippo": hippo_ad,
            "visual": visual_ad,
            "baseline": base_ad,
        }

    def _finalize_query_response(
        self,
        *,
        query_text: str,
        strategy: StrategyName,
        routing,
        ranked_lists: dict[str, list[EvidenceItem]],
        scoped_docs: dict[str, DocumentRecord],
        top_k: int,
        routing_ms: float,
        timings_ms: dict[str, float],
        t_start: float,
    ) -> tuple[QueryResponse, float]:
        tf = time.perf_counter()
        if "baseline" in routing.active_strategies:
            fused = ranked_lists["baseline"][:top_k]
        else:
            fused = fuse_evidence(ranked_lists, routing=routing, top_k=top_k, rrf_k=self.settings.rrf_k)
        fusion_ms = (time.perf_counter() - tf) * 1000.0

        ts = time.perf_counter()
        q_toks = set(tokenize(query_text))
        abstained = False
        if "baseline" not in routing.active_strategies:
            if not fused or not q_toks:
                abstained = True
            else:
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
        graph_paths = [item.graph_path for item in ranked_lists.get("graph", [])[:3] if item.graph_path]
        hippo_paths = [item.graph_path for item in ranked_lists.get("hippo", [])[:3] if item.graph_path]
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
                tree_ms=round(timings_ms.get("tree", 0.0), 3),
                graph_ms=round(timings_ms.get("graph", 0.0), 3),
                hippo_ms=round(timings_ms.get("hippo", 0.0), 3),
                visual_ms=round(timings_ms.get("visual", 0.0), 3),
                baseline_ms=round(timings_ms.get("baseline", 0.0), 3),
                fusion_ms=round(fusion_ms, 3),
                synthesis_ms=round(synthesis_ms, 3),
                total_ms=round(total_ms, 3),
            ),
            estimated_tokens=est_tokens,
        )
        return resp, fusion_ms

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

        scoped_docs, adapters = self._resolve_adapters(collection)
        t0 = time.perf_counter()
        routing = self.router.route(query_text, strategy_override=strategy)
        routing_ms = (time.perf_counter() - t0) * 1000.0

        ranked_lists: dict[str, list[EvidenceItem]] = {}
        timings_ms: dict[str, float] = {}
        if "baseline" in routing.active_strategies:
            tb = time.perf_counter()
            ranked_lists["baseline"] = adapters["baseline"].retrieve(query_text, top_k=top_k)
            timings_ms["baseline"] = (time.perf_counter() - tb) * 1000.0
        else:
            for strat in ("tree", "graph", "hippo", "visual"):
                if routing.weights.get(strat, 0.0) > 0:
                    ts_ad = time.perf_counter()
                    ranked_lists[strat] = adapters[strat].retrieve(query_text, top_k=max(top_k, 5))
                    timings_ms[strat] = (time.perf_counter() - ts_ad) * 1000.0

        resp, _ = self._finalize_query_response(
            query_text=query_text,
            strategy=strategy,
            routing=routing,
            ranked_lists=ranked_lists,
            scoped_docs=scoped_docs,
            top_k=top_k,
            routing_ms=routing_ms,
            timings_ms=timings_ms,
            t_start=t_start,
        )
        if use_cache:
            self.cache.put(query_text, strategy, top_k, collection, resp)
        return resp

    def query_stream(
        self,
        query_text: str,
        strategy: StrategyName = "auto",
        top_k: int = 5,
        collection: str | None = None,
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        """Execute query stage-by-stage, yielding `(event_type, payload)` tuples for SSE streaming."""
        t_start = time.perf_counter()
        scoped_docs, adapters = self._resolve_adapters(collection)

        t0 = time.perf_counter()
        routing = self.router.route(query_text, strategy_override=strategy)
        routing_ms = (time.perf_counter() - t0) * 1000.0
        yield "routing", {"routing": routing.model_dump(mode="json"), "routing_ms": round(routing_ms, 3)}

        ranked_lists: dict[str, list[EvidenceItem]] = {}
        timings_ms: dict[str, float] = {}
        active = ["baseline"] if "baseline" in routing.active_strategies else [
            s for s in ("tree", "graph", "hippo", "visual") if routing.weights.get(s, 0.0) > 0
        ]
        for strat in active:
            t_ad = time.perf_counter()
            limit = top_k if strat == "baseline" else max(top_k, 5)
            hits = adapters[strat].retrieve(query_text, top_k=limit)
            elapsed = (time.perf_counter() - t_ad) * 1000.0
            ranked_lists[strat] = hits
            timings_ms[strat] = elapsed
            yield "adapter", {
                "strategy": strat,
                "hit_count": len(hits),
                "latency_ms": round(elapsed, 3),
            }

        resp, fusion_ms = self._finalize_query_response(
            query_text=query_text,
            strategy=strategy,
            routing=routing,
            ranked_lists=ranked_lists,
            scoped_docs=scoped_docs,
            top_k=top_k,
            routing_ms=routing_ms,
            timings_ms=timings_ms,
            t_start=t_start,
        )
        yield "fusion", {"fused_count": len(resp.evidence), "fusion_ms": round(fusion_ms, 3)}
        yield "verification", resp.verification.model_dump(mode="json") if resp.verification else {}
        yield "done", resp.model_dump(mode="json")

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
