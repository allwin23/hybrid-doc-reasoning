"""Bridge between Django ORM persistence and the HybridRetrievalEngine."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings as django_settings
from django.db import transaction

from evals.runner import run_evaluation
from retrieval_engine.adapters.tree_adapter import iter_tree_nodes
from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import DocumentRecord, QueryResponse, StrategyName
from retrieval_web.models import (
    BenchmarkRun,
    DocumentPage,
    IndexedDocument,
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


def ingest_and_sync(paths: list[str | Path]) -> list[DocumentRecord]:
    """Ingest documents into the engine and synchronize Django ORM state."""
    engine = get_engine()
    docs = engine.ingest_paths(paths, persist=True)
    sync_documents_to_db(docs)
    return docs


def delete_document_and_sync(doc_id: str) -> bool:
    """Delete a document from both the engine and Django ORM."""
    engine = get_engine()
    removed = engine.delete_document(doc_id, persist=True)
    IndexedDocument.objects.filter(doc_id=doc_id).delete()
    return removed


def execute_and_log_query(
    query_text: str,
    strategy: StrategyName = "auto",
    top_k: int = 5,
) -> QueryResponse:
    """Execute a query against the engine and persist the full trace in QueryRunLog."""
    engine = get_engine()
    resp = engine.query(query_text, strategy=strategy, top_k=top_k)
    QueryRunLog.objects.create(
        query_text=resp.query,
        strategy_requested=resp.strategy_requested,
        query_intent=resp.routing.query_intent,
        weights_json=resp.routing.weights,
        answer_text=resp.answer,
        citations_json=[c.model_dump(mode="json") for c in resp.citations],
        tree_paths_json=resp.tree_paths,
        graph_paths_json=resp.graph_paths,
        hippo_paths_json=resp.hippo_paths,
        visual_hits_json=resp.visual_hits,
        latency_json=resp.latency.model_dump(mode="json"),
        total_ms=resp.latency.total_ms,
        estimated_tokens=resp.estimated_tokens,
    )
    return resp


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
