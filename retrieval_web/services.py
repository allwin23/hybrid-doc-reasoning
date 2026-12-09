"""Bridge between Django ORM persistence and the HybridRetrievalEngine."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any

from django.conf import settings as django_settings
from django.db import OperationalError, close_old_connections, transaction
from django.utils import timezone

from evals.runner import run_evaluation
from retrieval_engine.adapters.tree_adapter import iter_tree_nodes
from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import DocumentRecord, QueryResponse, StrategyName
from retrieval_web.models import (
    BenchmarkRun,
    DocumentPage,
    IndexedDocument,
    IngestionJob,
    KnowledgeEdge,
    KnowledgeEntity,
    QueryRunLog,
    SectionTreeNode,
    VisualRegionRecord,
)

_ENGINE_CACHE: dict[str, HybridRetrievalEngine] = {}


def get_engine(force_reload: bool = False) -> HybridRetrievalEngine:
    """Return cached HybridRetrievalEngine bound to Django's configured DATA_DIR."""
    data_dir = Path(django_settings.DATA_DIR)
    key = str(data_dir.resolve())
    if force_reload or key not in _ENGINE_CACHE:
        cfg = Settings.from_env(data_dir=data_dir)
        cfg.pages_dir.mkdir(parents=True, exist_ok=True)
        engine = HybridRetrievalEngine(settings=cfg)
        fixtures_dir = Path(django_settings.BASE_DIR) / "fixtures" / "docs"
        if engine.stats()["documents"] == 0 and fixtures_dir.exists():
            engine.ingest_paths([fixtures_dir], persist=True)
        _ENGINE_CACHE[key] = engine
    engine = _ENGINE_CACHE[key]
    db_ids = set(IndexedDocument.objects.values_list("doc_id", flat=True))
    engine_ids = set(engine.documents.keys())
    if db_ids != engine_ids:
        IndexedDocument.objects.exclude(doc_id__in=engine_ids).delete()
        missing = [doc for doc_id, doc in engine.documents.items() if doc_id not in db_ids]
        if missing:
            sync_documents_to_db(missing)
    return engine


def reset_engine_cache() -> None:
    """Clear in-process engine cache (used in tests or after index reset)."""
    _ENGINE_CACHE.clear()


@transaction.atomic
def sync_documents_to_db(docs: list[DocumentRecord]) -> int:
    """Upsert DocumentRecord structures into Django ORM tables."""
    synced = 0
    for doc in docs:
        obj, _ = IndexedDocument.objects.update_or_create(
            doc_id=doc.doc_id,
            defaults={
                "title": doc.title[:300],
                "source_path": doc.source_path,
                "doc_type": doc.doc_type,
                "collection": doc.collection or "default",
                "content_sha256": doc.content_sha256,
                "page_count": doc.page_count,
                "tree_node_count": sum(1 for _ in iter_tree_nodes(doc.tree)),
                "visual_region_count": len(doc.visual_regions),
                "entity_count": len(doc.entities),
                "edge_count": len(doc.edges),
            },
        )
        obj.pages.all().delete()
        DocumentPage.objects.bulk_create(
            [
                DocumentPage(
                    document=obj,
                    page_number=p.page_number,
                    layout_mode=p.layout_mode,
                    raw_text=p.raw_text,
                    image_filename=Path(p.image_path).name if p.image_path else "",
                )
                for p in doc.pages
            ]
        )

        obj.tree_nodes.all().delete()
        SectionTreeNode.objects.bulk_create(
            [
                SectionTreeNode(
                    document=obj,
                    node_id=node.node_id,
                    title=node.title[:300],
                    level=node.level,
                    breadcrumb=node.breadcrumb,
                    page_start=node.page_start,
                    page_end=node.page_end,
                    summary=node.summary,
                    token_count=node.token_count,
                )
                for node in iter_tree_nodes(doc.tree)
            ]
        )

        obj.entities.all().delete()
        KnowledgeEntity.objects.bulk_create(
            [
                KnowledgeEntity(
                    document=obj,
                    entity_id=ent.entity_id[:240],
                    name=ent.name[:240],
                    entity_type=ent.entity_type[:64],
                    description=ent.description,
                    page_number=ent.page_number,
                    section_breadcrumb=ent.section_breadcrumb,
                )
                for ent in doc.entities
            ]
        )

        obj.edges.all().delete()
        KnowledgeEdge.objects.bulk_create(
            [
                KnowledgeEdge(
                    document=obj,
                    source=ed.source[:240],
                    target=ed.target[:240],
                    relation=ed.relation[:80],
                    weight=ed.weight,
                    evidence=ed.evidence,
                    page_number=ed.page_number,
                )
                for ed in doc.edges
            ]
        )

        obj.visual_regions.all().delete()
        VisualRegionRecord.objects.bulk_create(
            [
                VisualRegionRecord(
                    document=obj,
                    region_id=vr.region_id[:200],
                    page_number=vr.page_number,
                    region_type=vr.region_type,
                    title=vr.title[:300],
                    bbox_json=vr.bbox,
                    headers_json=vr.headers,
                    rows_json=vr.rows,
                    series_json=vr.series,
                )
                for vr in doc.visual_regions
            ]
        )
        synced += 1
    return synced


def ingest_and_sync(paths: list[str | Path], collection: str = "default") -> list[DocumentRecord]:
    """Ingest documents into the engine, track IngestionJob, and synchronize Django ORM state."""
    job_id = uuid.uuid4().hex[:12]
    job = IngestionJob.objects.create(
        job_id=job_id,
        collection=collection or "default",
        source_description=", ".join(str(p) for p in paths)[:500],
        status="running",
    )
    t0 = time.perf_counter()
    try:
        engine = get_engine()
        docs = engine.ingest_paths(paths, persist=True, collection=collection or "default")
        sync_documents_to_db(docs)
        job.status = "completed"
        job.document_count = len(docs)
        job.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job.finished_at = timezone.now()
        job.save()
        return docs
    except Exception as exc:
        job.status = "failed"
        job.error_message = str(exc)
        job.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job.finished_at = timezone.now()
        job.save()
        raise


def _update_job_with_retry(job_id: str, **fields: Any) -> None:
    for attempt in range(8):
        try:
            IngestionJob.objects.filter(job_id=job_id).update(**fields)
            return
        except OperationalError:
            if attempt == 7:
                raise
            time.sleep(0.05 * (attempt + 1))


def enqueue_async_ingest(paths: list[str | Path], collection: str = "default") -> IngestionJob:
    """Create a pending IngestionJob and start background worker after transaction commit."""
    job_id = uuid.uuid4().hex[:12]
    job = IngestionJob.objects.create(
        job_id=job_id,
        collection=collection or "default",
        source_description=", ".join(str(p) for p in paths)[:500],
        status="pending",
    )

    def _worker() -> None:
        close_old_connections()
        t0 = time.perf_counter()
        _update_job_with_retry(job_id, status="running")
        try:
            engine = get_engine()
            docs = engine.ingest_paths(paths, persist=True, collection=collection or "default")
            for attempt in range(8):
                try:
                    sync_documents_to_db(docs)
                    break
                except OperationalError:
                    if attempt == 7:
                        raise
                    time.sleep(0.05 * (attempt + 1))
            _update_job_with_retry(
                job_id,
                status="completed",
                document_count=len(docs),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                finished_at=timezone.now(),
            )
        except Exception as exc:
            _update_job_with_retry(
                job_id,
                status="failed",
                error_message=str(exc),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                finished_at=timezone.now(),
            )
        finally:
            close_old_connections()

    worker_thread = threading.Thread(target=_worker, daemon=True)
    transaction.on_commit(worker_thread.start)
    return job


def reindex_document_and_sync(doc_id: str) -> DocumentRecord | None:
    """Force re-ingestion of a document from its source_path and sync ORM."""
    engine = get_engine()
    existing = engine.documents.get(doc_id)
    if existing is None:
        return None
    src = Path(existing.source_path)
    if not src.exists():
        raise FileNotFoundError(f"Source file no longer exists on disk: {src}")
    docs = engine.ingest_paths([src], persist=True, collection=existing.collection, force=True)
    sync_documents_to_db(docs)
    return docs[0] if docs else None


def delete_document_and_sync(doc_id: str) -> bool:
    """Delete a document from both the engine and Django ORM."""
    engine = get_engine()
    removed = engine.delete_document(doc_id, persist=True)
    IndexedDocument.objects.filter(doc_id=doc_id).delete()
    return removed


def clear_collection_and_sync(collection: str) -> int:
    """Delete all documents belonging to `collection` from both engine and Django ORM."""
    engine = get_engine()
    target_ids = [doc_id for doc_id, doc in engine.documents.items() if doc.collection == collection]
    for doc_id in target_ids:
        engine.delete_document(doc_id, persist=False)
    if target_ids:
        engine.save()
    IndexedDocument.objects.filter(collection=collection).delete()
    return len(target_ids)


def execute_and_log_query(
    query_text: str,
    strategy: StrategyName = "auto",
    top_k: int = 5,
    collection: str | None = None,
) -> QueryResponse:
    """Execute a query against the engine and persist the full trace in QueryRunLog."""
    engine = get_engine()
    resp = engine.query(query_text, strategy=strategy, top_k=top_k, collection=collection)
    QueryRunLog.objects.create(
        query_text=resp.query,
        collection=collection or "all",
        strategy_requested=resp.strategy_requested,
        query_intent=resp.routing.query_intent,
        weights_json=resp.routing.weights,
        answer_text=resp.answer,
        citations_json=[c.model_dump(mode="json") for c in resp.citations],
        verification_json=resp.verification.model_dump(mode="json") if resp.verification else {},
        grounding_score=resp.verification.grounding_score if resp.verification else 0.0,
        abstained=resp.abstained,
        tree_paths_json=resp.tree_paths,
        graph_paths_json=resp.graph_paths,
        hippo_paths_json=resp.hippo_paths,
        visual_hits_json=resp.visual_hits,
        latency_json=resp.latency.model_dump(mode="json"),
        total_ms=resp.latency.total_ms,
        estimated_tokens=resp.estimated_tokens,
    )
    return resp


def get_graph_subgraph(entity_query: str = "", hops: int = 2, max_nodes: int = 35) -> dict[str, Any]:
    """Return an interactive LightRAG + HippoRAG entity/relation subgraph around a seed entity."""
    engine = get_engine()
    g = engine.graph_adapter.graph
    if g.number_of_nodes() == 0:
        return {"nodes": [], "edges": [], "seed": entity_query}

    matched_seeds: list[str] = []
    q_lower = entity_query.strip().lower()
    if q_lower:
        for node in g.nodes:
            if q_lower in str(node).lower():
                matched_seeds.append(str(node))
    if not matched_seeds:
        # Pick top-degree hub nodes
        deg_sorted = sorted(g.degree, key=lambda pair: pair[1], reverse=True)
        matched_seeds = [str(n) for n, _ in deg_sorted[:3]]

    visited: set[str] = set(matched_seeds[:3])
    frontier: set[str] = set(visited)
    for _ in range(max(1, min(3, hops))):
        next_frontier: set[str] = set()
        for node in frontier:
            for nbr in list(g.successors(node)) + list(g.predecessors(node)):
                if len(visited) + len(next_frontier) >= max_nodes:
                    break
                if nbr not in visited:
                    next_frontier.add(str(nbr))
        visited.update(next_frontier)
        frontier = next_frontier
        if len(visited) >= max_nodes:
            break

    nodes = [
        {
            "id": n,
            "entity_type": g.nodes[n].get("entity_type", "Component"),
            "degree": int(g.degree(n)),
            "is_seed": n in matched_seeds,
        }
        for n in sorted(visited)
    ]
    edges = []
    seen_e: set[tuple[str, str, str]] = set()
    for u, v, data in g.edges(data=True):
        if u in visited and v in visited:
            rel = str(data.get("relation", "RELATED_TO"))
            sig = (str(u), rel, str(v))
            if sig not in seen_e:
                seen_e.add(sig)
                edges.append(
                    {
                        "source": str(u),
                        "target": str(v),
                        "relation": rel,
                        "doc_id": data.get("doc_id", ""),
                        "page_number": data.get("page_number", 1),
                    }
                )
    return {"seed": entity_query, "nodes": nodes, "edges": edges}


def run_and_record_benchmark(top_k: int = 5) -> dict[str, Any]:
    """Run the reproducible Baseline vs. Hybrid benchmark and persist a BenchmarkRun."""
    summary = run_evaluation(
        data_dir=Path(django_settings.DATA_DIR),
        top_k=top_k,
    )
    b = summary["overall"]["baseline"]
    h = summary["overall"]["hybrid"]
    BenchmarkRun.objects.create(
        top_k=top_k,
        query_count=b["query_count"],
        baseline_hit_at_k=b["hit_at_k"],
        hybrid_hit_at_k=h["hit_at_k"],
        baseline_citation_acc=b["citation_accuracy"],
        hybrid_citation_acc=h["citation_accuracy"],
        baseline_p50_ms=b["p50_latency_ms"],
        hybrid_p50_ms=h["p50_latency_ms"],
        summary_json=summary,
    )
    return summary
