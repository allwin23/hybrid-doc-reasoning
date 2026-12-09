"""Django views for the interactive workbench, KG explorer, job monitor, and JSON REST API."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from django.conf import settings as django_settings
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Avg, Count, Q, Sum
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from retrieval_web.models import (
    BenchmarkRun,
    IndexedDocument,
    IngestionJob,
    KnowledgeEntity,
    QueryFeedback,
    QueryRunLog,
    VisualRegionRecord,
)
from retrieval_web.security import authorize_api_request
from retrieval_web.services import (
    clear_collection_and_sync,
    delete_document_and_sync,
    enqueue_async_ingest,
    execute_and_log_query,
    get_engine,
    get_graph_subgraph,
    ingest_and_sync,
    reindex_document_and_sync,
    run_and_record_benchmark,
)

VALID_STRATEGIES = {"auto", "tree", "graph", "hippo", "visual", "hybrid", "baseline"}
ALLOWED_UPLOAD_EXTENSIONS = {".md", ".markdown", ".txt", ".json", ".pdf", ".html", ".htm"}


def _parse_json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON payload: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("JSON payload must be an object.")
    return data


def _parse_int_param(request: HttpRequest, name: str, default: int, min_val: int, max_val: int) -> int:
    raw = request.GET.get(name)
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except ValueError as exc:
        raise ValueError(f"`{name}` must be an integer.") from exc
    return max(min_val, min(max_val, val))


@require_GET
def workbench(request: HttpRequest) -> HttpResponse:
    engine = get_engine()
    recent_queries = list(QueryRunLog.objects.all()[:8])
    documents = list(IndexedDocument.objects.all())
    collections = sorted({d.collection for d in documents} | {"default"})
    latest_bench = BenchmarkRun.objects.first()
    eval_summary = latest_bench.summary_json if latest_bench else _load_disk_eval_summary()
    return render(
        request,
        "retrieval_web/workbench.html",
        {
            "stats": engine.stats(),
            "documents": documents,
            "collections": collections,
            "recent_queries": recent_queries,
            "eval_summary": eval_summary,
        },
    )


@require_GET
def corpus_explorer(request: HttpRequest) -> HttpResponse:
    get_engine()
    qs = IndexedDocument.objects.prefetch_related("pages", "tree_nodes", "visual_regions").all()
    q_filter = request.GET.get("q", "").strip()
    collection_filter = request.GET.get("collection", "").strip()
    doc_type_filter = request.GET.get("doc_type", "").strip()
    if q_filter:
        qs = qs.filter(Q(doc_id__icontains=q_filter) | Q(title__icontains=q_filter))
    if collection_filter:
        qs = qs.filter(collection=collection_filter)
    if doc_type_filter:
        qs = qs.filter(doc_type=doc_type_filter)

    all_collections = sorted(set(IndexedDocument.objects.values_list("collection", flat=True)) | {"default"})
    return render(
        request,
        "retrieval_web/corpus.html",
        {
            "documents": list(qs),
            "collections": all_collections,
            "q_filter": q_filter,
            "collection_filter": collection_filter,
            "doc_type_filter": doc_type_filter,
        },
    )


@require_GET
def document_detail(request: HttpRequest, doc_id: str) -> HttpResponse:
    get_engine()
    doc = get_object_or_404(IndexedDocument, doc_id=doc_id)
    return render(
        request,
        "retrieval_web/document_detail.html",
        {
            "doc": doc,
            "pages": doc.pages.all(),
            "tree_nodes": doc.tree_nodes.all(),
            "visual_regions": doc.visual_regions.all(),
            "entities": doc.entities.all()[:40],
            "edges": doc.edges.all()[:40],
        },
    )


@require_GET
def graph_explorer(request: HttpRequest) -> HttpResponse:
    get_engine()
    entity = request.GET.get("entity", "").strip()
    try:
        hops = _parse_int_param(request, "hops", default=2, min_val=1, max_val=3)
    except ValueError:
        hops = 2
    subgraph = get_graph_subgraph(entity_query=entity, hops=hops)
    return render(
        request,
        "retrieval_web/graph_explorer.html",
        {"subgraph": subgraph, "entity_query": entity, "hops": hops},
    )


@require_GET
def jobs_monitor(request: HttpRequest) -> HttpResponse:
    get_engine()
    jobs = list(IngestionJob.objects.all()[:30])
    return render(request, "retrieval_web/jobs.html", {"jobs": jobs})


@require_GET
def trace_detail(request: HttpRequest, trace_id: int) -> HttpResponse:
    trace = get_object_or_404(QueryRunLog, id=trace_id)
    feedbacks = list(trace.feedbacks.all())
    return render(request, "retrieval_web/trace_detail.html", {"trace": trace, "feedbacks": feedbacks})


@require_GET
def visual_gallery(request: HttpRequest) -> HttpResponse:
    get_engine()
    region_type = request.GET.get("region_type", "").strip()
    qs = VisualRegionRecord.objects.select_related("document").all()
    if region_type:
        qs = qs.filter(region_type=region_type)
    return render(
        request,
        "retrieval_web/visual_gallery.html",
        {"regions": list(qs), "region_type": region_type},
    )


@require_GET
def health_live(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "alive", "framework": "django"})


@require_GET
def health_ready(request: HttpRequest) -> JsonResponse:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        engine = get_engine()
        return JsonResponse({"status": "ready", "framework": "django", "stats": engine.stats()})
    except Exception as exc:
        return JsonResponse({"status": "not_ready", "error": str(exc)}, status=503)


@require_GET
def health_api(request: HttpRequest) -> JsonResponse:
    engine = get_engine()
    return JsonResponse(
        {
            "status": "ok",
            "framework": "django",
            "stats": engine.stats(),
            "db_counts": {
                "documents": IndexedDocument.objects.count(),
                "query_logs": QueryRunLog.objects.count(),
                "benchmark_runs": BenchmarkRun.objects.count(),
                "ingestion_jobs": IngestionJob.objects.count(),
            },
        }
    )


@require_GET
def schema_api(request: HttpRequest) -> JsonResponse:
    return JsonResponse(
        {
            "service": "Hybrid Document Reasoning Engine (Django)",
            "version": "0.2.0",
            "paradigms": ["PageIndex (tree)", "LightRAG (graph)", "HippoRAG (ppr)", "ColPali (visual)"],
            "endpoints": [
                {"method": "GET", "path": "/health/live", "summary": "Liveness probe"},
                {"method": "GET", "path": "/health/ready", "summary": "Readiness probe (DB + index)"},
                {"method": "GET", "path": "/api/health", "summary": "Corpus and DB diagnostics"},
                {"method": "GET", "path": "/api/documents", "summary": "List/search/paginate documents"},
                {"method": "GET,DELETE", "path": "/api/documents/<doc_id>", "summary": "Inspect or delete document"},
                {"method": "POST", "path": "/api/ingest", "summary": "Ingest paths or fixtures (sync/async)"},
                {"method": "POST", "path": "/api/ingest/upload", "summary": "Upload & ingest document"},
                {"method": "GET", "path": "/api/jobs", "summary": "List ingestion jobs"},
                {"method": "GET", "path": "/api/jobs/<job_id>", "summary": "Check ingestion job status"},
                {"method": "POST", "path": "/api/query", "summary": "Run 4-paradigm query with citation verification"},
                {"method": "GET", "path": "/api/query/stream", "summary": "Stream stage-by-stage SSE retrieval events"},
                {"method": "POST", "path": "/api/query/batch", "summary": "Run up to 20 queries with aggregate latency"},
                {"method": "GET", "path": "/api/history", "summary": "Paginated query history"},
                {"method": "GET", "path": "/api/traces/<trace_id>", "summary": "Inspect persisted query trace"},
                {"method": "GET", "path": "/api/graph/subgraph", "summary": "Query interactive KG subgraph"},
                {"method": "GET,POST", "path": "/api/eval/summary", "summary": "Load or run benchmark ablation"},
            ],
        }
    )


@require_GET
def documents_api(request: HttpRequest) -> JsonResponse:
    collection = request.GET.get("collection", "").strip()
    key_obj, err = authorize_api_request(request, requested_collection=collection or None)
    if err is not None:
        return err
    if key_obj and key_obj.collection_scope and not collection:
        collection = key_obj.collection_scope

    get_engine()
    try:
        page_num = _parse_int_param(request, "page", default=1, min_val=1, max_val=1000)
        page_size = _parse_int_param(request, "page_size", default=20, min_val=1, max_val=100)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    qs = IndexedDocument.objects.all()
    q_filter = request.GET.get("q", "").strip()
    doc_type = request.GET.get("doc_type", "").strip()
    if q_filter:
        qs = qs.filter(Q(doc_id__icontains=q_filter) | Q(title__icontains=q_filter))
    if collection:
        qs = qs.filter(collection=collection)
    if doc_type:
        qs = qs.filter(doc_type=doc_type)

    paginator = Paginator(qs, page_size)
    page_obj = paginator.get_page(page_num)
    docs = [
        {
            "doc_id": d.doc_id,
            "title": d.title,
            "doc_type": d.doc_type,
            "collection": d.collection,
            "page_count": d.page_count,
            "tree_node_count": d.tree_node_count,
            "visual_region_count": d.visual_region_count,
            "entity_count": d.entity_count,
            "edge_count": d.edge_count,
        }
        for d in page_obj.object_list
    ]
    return JsonResponse(
        {
            "total": paginator.count,
            "page": page_obj.number,
            "page_size": page_size,
            "num_pages": paginator.num_pages,
            "documents": docs,
        }
    )


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def document_detail_api(request: HttpRequest, doc_id: str) -> JsonResponse:
    get_engine()
    if request.method == "DELETE":
        removed = delete_document_and_sync(doc_id)
        if not removed:
            return JsonResponse({"error": f"Document `{doc_id}` not found."}, status=404)
        return JsonResponse({"deleted": doc_id, "stats": get_engine().stats()})
    doc = get_object_or_404(IndexedDocument, doc_id=doc_id)
    return JsonResponse(
        {
            "doc_id": doc.doc_id,
            "title": doc.title,
            "doc_type": doc.doc_type,
            "collection": doc.collection,
            "page_count": doc.page_count,
            "tree_nodes": list(
                doc.tree_nodes.values("node_id", "title", "level", "breadcrumb", "page_start", "page_end", "token_count")
            ),
            "visual_regions": list(
                doc.visual_regions.values("region_id", "page_number", "region_type", "title", "bbox_json")
            ),
            "edges": list(doc.edges.values("source", "relation", "target", "weight", "page_number")[:50]),
        }
    )


@require_GET
def document_tree_api(request: HttpRequest, doc_id: str) -> JsonResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    engine = get_engine()
    doc = engine.documents.get(doc_id)
    if doc is None:
        return JsonResponse({"error": f"Document `{doc_id}` not found."}, status=404)
    return JsonResponse(
        {
            "doc_id": doc.doc_id,
            "title": doc.title,
            "collection": doc.collection,
            "tree": [node.model_dump(mode="json") for node in doc.tree],
        }
    )


@csrf_exempt
@require_POST
def document_reindex_api(request: HttpRequest, doc_id: str) -> JsonResponse:
    get_engine()
    try:
        doc = reindex_document_and_sync(doc_id)
    except FileNotFoundError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    if doc is None:
        return JsonResponse({"error": f"Document `{doc_id}` not found."}, status=404)
    return JsonResponse(
        {
            "reindexed": doc.doc_id,
            "content_sha256": doc.content_sha256,
            "pages": doc.page_count,
            "stats": get_engine().stats(),
        }
    )


@csrf_exempt
@require_POST
def ingest_api(request: HttpRequest) -> JsonResponse:
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    raw_col = str(payload.get("collection") or "").strip()
    key_obj, err = authorize_api_request(request, requested_collection=raw_col or None)
    if err is not None:
        return err
    collection = raw_col or (key_obj.collection_scope if key_obj and key_obj.collection_scope else "default")
    async_mode = bool(payload.get("async_mode", False))

    targets: list[str | Path] = []
    if payload.get("use_fixtures"):
        targets.append(Path(django_settings.BASE_DIR) / "fixtures" / "docs")
    raw_paths = payload.get("paths") or []
    if not isinstance(raw_paths, list) or not all(isinstance(p, str) and p.strip() for p in raw_paths):
        return JsonResponse({"error": "`paths` must be a list of non-empty path strings."}, status=400)
    targets.extend(raw_paths)

    if not targets:
        return JsonResponse({"error": "Provide `paths` or set `use_fixtures=true`."}, status=400)

    if async_mode:
        job = enqueue_async_ingest(targets, collection=collection)
        return JsonResponse({"job_id": job.job_id, "status": job.status, "collection": job.collection}, status=202)

    try:
        docs = ingest_and_sync(targets, collection=collection)
    except FileNotFoundError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(
        {
            "ingested": [
                {
                    "doc_id": d.doc_id,
                    "title": d.title,
                    "collection": d.collection,
                    "pages": d.page_count,
                    "visual_regions": len(d.visual_regions),
                }
                for d in docs
            ],
            "stats": get_engine().stats(),
        }
    )


@csrf_exempt
@require_POST
def ingest_upload_api(request: HttpRequest) -> JsonResponse:
    raw_col = str(request.POST.get("collection") or "").strip()
    key_obj, err = authorize_api_request(request, requested_collection=raw_col or None)
    if err is not None:
        return err

    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"error": "Missing multipart file field `file`."}, status=400)

    collection = raw_col or (key_obj.collection_scope if key_obj and key_obj.collection_scope else "default")
    safe_name = Path(uploaded.name or "document.md").name
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        return JsonResponse(
            {"error": f"Unsupported file extension `{ext}`. Allowed: {sorted(ALLOWED_UPLOAD_EXTENSIONS)}"},
            status=400,
        )
    if uploaded.size == 0:
        return JsonResponse({"error": "Uploaded file is empty."}, status=400)

    upload_dir = Path(django_settings.DATA_DIR) / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / safe_name
    with dest.open("wb") as out:
        for chunk in uploaded.chunks():
            out.write(chunk)

    try:
        docs = ingest_and_sync([dest], collection=collection)
    except ValueError as exc:
        if dest.exists():
            dest.unlink()
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(
        {
            "ingested": [
                {"doc_id": d.doc_id, "title": d.title, "collection": d.collection, "pages": d.page_count}
                for d in docs
            ],
            "stats": get_engine().stats(),
        }
    )


@require_GET
def jobs_api(request: HttpRequest) -> JsonResponse:
    try:
        page_num = _parse_int_param(request, "page", default=1, min_val=1, max_val=1000)
        page_size = _parse_int_param(request, "page_size", default=20, min_val=1, max_val=100)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    status_filter = request.GET.get("status", "").strip()
    qs = IngestionJob.objects.all()
    if status_filter:
        qs = qs.filter(status=status_filter)
    paginator = Paginator(qs, page_size)
    page_obj = paginator.get_page(page_num)
    rows = [
        {
            "job_id": j.job_id,
            "collection": j.collection,
            "status": j.status,
            "document_count": j.document_count,
            "duration_ms": j.duration_ms,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat(),
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
        }
        for j in page_obj.object_list
    ]
    return JsonResponse(
        {
            "total": paginator.count,
            "page": page_obj.number,
            "page_size": page_size,
            "num_pages": paginator.num_pages,
            "jobs": rows,
        }
    )


@require_GET
def job_detail_api(request: HttpRequest, job_id: str) -> JsonResponse:
    job = get_object_or_404(IngestionJob, job_id=job_id)
    return JsonResponse(
        {
            "job_id": job.job_id,
            "collection": job.collection,
            "source_description": job.source_description,
            "status": job.status,
            "document_count": job.document_count,
            "duration_ms": job.duration_ms,
            "error_message": job.error_message,
            "created_at": job.created_at.isoformat(),
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        }
    )


@csrf_exempt
@require_POST
def query_api(request: HttpRequest) -> JsonResponse:
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    raw_col = payload.get("collection")
    req_col = str(raw_col).strip() if raw_col else None
    key_obj, err = authorize_api_request(request, requested_collection=req_col)
    if err is not None:
        return err

    query_text = str(payload.get("query") or "").strip()
    if not query_text:
        return JsonResponse({"error": "`query` must be a non-empty string."}, status=400)

    strategy = str(payload.get("strategy") or "auto")
    if strategy not in VALID_STRATEGIES:
        return JsonResponse({"error": f"Unsupported strategy `{strategy}`."}, status=400)

    collection = req_col or (key_obj.collection_scope if key_obj and key_obj.collection_scope else None)

    raw_top_k = payload.get("top_k", 5)
    if isinstance(raw_top_k, bool):
        return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
    try:
        top_k = int(raw_top_k)
    except (TypeError, ValueError):
        return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
    top_k = max(1, min(20, top_k))

    resp = execute_and_log_query(query_text, strategy=strategy, top_k=top_k, collection=collection)  # type: ignore[arg-type]
    return JsonResponse(resp.model_dump(mode="json"))


@require_GET
def query_stream_api(request: HttpRequest) -> HttpResponse:
    req_col = request.GET.get("collection", "").strip() or None
    key_obj, err = authorize_api_request(request, requested_collection=req_col)
    if err is not None:
        return err

    query_text = request.GET.get("query", "").strip()
    if not query_text:
        return JsonResponse({"error": "`query` query parameter must be non-empty."}, status=400)

    strategy = request.GET.get("strategy", "auto").strip() or "auto"
    if strategy not in VALID_STRATEGIES:
        return JsonResponse({"error": f"Unsupported strategy `{strategy}`."}, status=400)

    try:
        top_k = _parse_int_param(request, "top_k", default=5, min_val=1, max_val=20)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    collection = req_col or (key_obj.collection_scope if key_obj and key_obj.collection_scope else None)
    engine = get_engine()

    def _event_stream():
        for event_name, payload in engine.query_stream(
            query_text, strategy=strategy, top_k=top_k, collection=collection  # type: ignore[arg-type]
        ):
            if event_name == "done":
                QueryRunLog.objects.create(
                    query_text=payload["query"],
                    collection=collection or "all",
                    strategy_requested=payload["strategy_requested"],
                    query_intent=payload["routing"]["query_intent"],
                    weights_json=payload["routing"]["weights"],
                    answer_text=payload["answer"],
                    citations_json=payload["citations"],
                    verification_json=payload.get("verification") or {},
                    grounding_score=(payload.get("verification") or {}).get("grounding_score", 0.0),
                    abstained=payload.get("abstained", False),
                    tree_paths_json=payload.get("tree_paths", []),
                    graph_paths_json=payload.get("graph_paths", []),
                    hippo_paths_json=payload.get("hippo_paths", []),
                    visual_hits_json=payload.get("visual_hits", []),
                    latency_json=payload.get("latency", {}),
                    total_ms=payload.get("latency", {}).get("total_ms", 0.0),
                    estimated_tokens=payload.get("estimated_tokens", 0),
                )
            yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"

    response = StreamingHttpResponse(_event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    return response


@csrf_exempt
@require_POST
def query_batch_api(request: HttpRequest) -> JsonResponse:
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    raw_col = payload.get("collection")
    req_col = str(raw_col).strip() if raw_col else None
    key_obj, err = authorize_api_request(request, requested_collection=req_col)
    if err is not None:
        return err

    queries = payload.get("queries")
    if not isinstance(queries, list) or not queries or len(queries) > 20:
        return JsonResponse({"error": "`queries` must be a non-empty list of 1..20 strings."}, status=400)

    strategy = str(payload.get("strategy") or "auto")
    if strategy not in VALID_STRATEGIES:
        return JsonResponse({"error": f"Unsupported strategy `{strategy}`."}, status=400)

    raw_top_k = payload.get("top_k", 5)
    if isinstance(raw_top_k, bool):
        return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
    try:
        top_k = int(raw_top_k)
    except (TypeError, ValueError):
        return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
    top_k = max(1, min(20, top_k))
    collection = req_col or (key_obj.collection_scope if key_obj and key_obj.collection_scope else None)

    results = []
    latencies: list[float] = []
    for raw_q in queries:
        q_str = str(raw_q or "").strip()
        if not q_str:
            return JsonResponse({"error": "All items in `queries` must be non-empty strings."}, status=400)
        resp = execute_and_log_query(q_str, strategy=strategy, top_k=top_k, collection=collection)  # type: ignore[arg-type]
        latencies.append(resp.latency.total_ms)
        results.append(resp.model_dump(mode="json"))

    sorted_lat = sorted(latencies)
    p50 = sorted_lat[len(sorted_lat) // 2]
    p95 = sorted_lat[min(len(sorted_lat) - 1, int(0.95 * (len(sorted_lat) - 1)))]
    return JsonResponse(
        {
            "count": len(results),
            "p50_latency_ms": round(p50, 3),
            "p95_latency_ms": round(p95, 3),
            "results": results,
        }
    )


@require_GET
def history_api(request: HttpRequest) -> JsonResponse:
    try:
        limit = _parse_int_param(request, "limit", default=20, min_val=1, max_val=50)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    qs = QueryRunLog.objects.all()
    collection = request.GET.get("collection", "").strip()
    intent = request.GET.get("intent", "").strip()
    if collection:
        qs = qs.filter(collection=collection)
    if intent:
        qs = qs.filter(query_intent=intent)

    rows = [
        {
            "id": r.id,
            "query": r.query_text,
            "collection": r.collection,
            "strategy_requested": r.strategy_requested,
            "query_intent": r.query_intent,
            "grounding_score": r.grounding_score,
            "abstained": r.abstained,
            "total_ms": r.total_ms,
            "estimated_tokens": r.estimated_tokens,
            "created_at": r.created_at.isoformat(),
        }
        for r in qs[:limit]
    ]
    return JsonResponse({"history": rows})


@require_GET
def trace_detail_api(request: HttpRequest, trace_id: int) -> JsonResponse:
    row = get_object_or_404(QueryRunLog, id=trace_id)
    return JsonResponse(
        {
            "id": row.id,
            "query": row.query_text,
            "collection": row.collection,
            "strategy_requested": row.strategy_requested,
            "query_intent": row.query_intent,
            "weights": row.weights_json,
            "answer": row.answer_text,
            "citations": row.citations_json,
            "verification": row.verification_json,
            "grounding_score": row.grounding_score,
            "abstained": row.abstained,
            "tree_paths": row.tree_paths_json,
            "graph_paths": row.graph_paths_json,
            "hippo_paths": row.hippo_paths_json,
            "visual_hits": row.visual_hits_json,
            "latency": row.latency_json,
            "estimated_tokens": row.estimated_tokens,
            "created_at": row.created_at.isoformat(),
        }
    )


@require_GET
def history_export_csv(request: HttpRequest) -> HttpResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "collection",
            "strategy_requested",
            "query_intent",
            "grounding_score",
            "abstained",
            "total_ms",
            "estimated_tokens",
            "query",
        ]
    )
    for row in QueryRunLog.objects.all()[:500]:
        writer.writerow(
            [
                row.id,
                row.created_at.isoformat(),
                row.collection,
                row.strategy_requested,
                row.query_intent,
                row.grounding_score,
                row.abstained,
                row.total_ms,
                row.estimated_tokens,
                row.query_text,
            ]
        )
    resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="query_history.csv"'
    return resp


@require_GET
def eval_export_markdown(request: HttpRequest) -> HttpResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    md_path = Path(django_settings.BASE_DIR) / "evals" / "results" / "latest_eval.md"
    if not md_path.exists():
        run_and_record_benchmark(top_k=5)
    resp = HttpResponse(md_path.read_text(encoding="utf-8"), content_type="text/markdown; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="evaluation_report.md"'
    return resp


@csrf_exempt
@require_POST
def trace_feedback_api(request: HttpRequest, trace_id: int) -> JsonResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    trace = get_object_or_404(QueryRunLog, id=trace_id)
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    rating = payload.get("rating")
    if isinstance(rating, bool) or rating not in (1, -1):
        return JsonResponse({"error": "`rating` must be 1 or -1."}, status=400)
    comment = str(payload.get("comment") or "").strip()[:1000]
    fb = QueryFeedback.objects.create(trace=trace, rating=rating, comment=comment)
    return JsonResponse(
        {
            "id": fb.id,
            "trace_id": trace.id,
            "rating": fb.rating,
            "comment": fb.comment,
            "created_at": fb.created_at.isoformat(),
        },
        status=201,
    )


@require_GET
def metrics_api(request: HttpRequest) -> HttpResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    engine = get_engine()
    stats = engine.stats()
    cache = stats.get("cache", {})
    avg_ground = QueryRunLog.objects.aggregate(avg=Avg("grounding_score")).get("avg") or 0.0
    pos_fb = QueryFeedback.objects.filter(rating=1).count()
    neg_fb = QueryFeedback.objects.filter(rating=-1).count()

    lines = [
        "# HELP hdr_documents_total Total indexed documents",
        "# TYPE hdr_documents_total gauge",
        f"hdr_documents_total {stats.get('documents', 0)}",
        "# HELP hdr_pages_total Total indexed pages",
        "# TYPE hdr_pages_total gauge",
        f"hdr_pages_total {stats.get('pages', 0)}",
        "# HELP hdr_queries_total Total persisted query runs",
        "# TYPE hdr_queries_total counter",
        f"hdr_queries_total {QueryRunLog.objects.count()}",
        "# HELP hdr_cache_hits_total Query LRU cache hits",
        "# TYPE hdr_cache_hits_total counter",
        f"hdr_cache_hits_total {cache.get('hits', 0)}",
        "# HELP hdr_cache_misses_total Query LRU cache misses",
        "# TYPE hdr_cache_misses_total counter",
        f"hdr_cache_misses_total {cache.get('misses', 0)}",
        "# HELP hdr_avg_grounding_score Mean citation grounding verification score",
        "# TYPE hdr_avg_grounding_score gauge",
        f"hdr_avg_grounding_score {avg_ground:.4f}",
        "# HELP hdr_feedback_positive_total Helpful query ratings",
        "# TYPE hdr_feedback_positive_total counter",
        f"hdr_feedback_positive_total {pos_fb}",
        "# HELP hdr_feedback_negative_total Needs-improvement query ratings",
        "# TYPE hdr_feedback_negative_total counter",
        f"hdr_feedback_negative_total {neg_fb}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; version=0.0.4; charset=utf-8")


@require_GET
def graph_subgraph_api(request: HttpRequest) -> JsonResponse:
    entity = request.GET.get("entity", "").strip()
    try:
        hops = _parse_int_param(request, "hops", default=2, min_val=1, max_val=3)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(get_graph_subgraph(entity_query=entity, hops=hops))


@require_GET
def graph_mermaid_api(request: HttpRequest) -> HttpResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    entity = request.GET.get("entity", "").strip()
    try:
        hops = _parse_int_param(request, "hops", default=2, min_val=1, max_val=3)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    sg = get_graph_subgraph(entity_query=entity, hops=hops)

    def _safe_id(name: str) -> str:
        return "".join(ch if ch.isalnum() else "_" for ch in name).strip("_") or "node"

    lines = ["flowchart LR"]
    for node in sg["nodes"]:
        nid = _safe_id(node["id"])
        label = node["id"].replace('"', "'")
        lines.append(f'  {nid}["{label}"]')
    for edge in sg["edges"]:
        s = _safe_id(edge["source"])
        t = _safe_id(edge["target"])
        rel = edge["relation"].replace('"', "'")
        lines.append(f'  {s} -->|"{rel}"| {t}')
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


@require_GET
def graph_entities_api(request: HttpRequest) -> JsonResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    get_engine()
    q = request.GET.get("q", "").strip()
    entity_type = request.GET.get("entity_type", "").strip()
    qs = KnowledgeEntity.objects.select_related("document").all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q))
    if entity_type:
        qs = qs.filter(entity_type=entity_type)
    rows = [
        {
            "entity_id": e.entity_id,
            "name": e.name,
            "entity_type": e.entity_type,
            "doc_id": e.document.doc_id,
            "page_number": e.page_number,
            "section_breadcrumb": e.section_breadcrumb,
        }
        for e in qs[:100]
    ]
    return JsonResponse({"count": len(rows), "entities": rows})


@require_GET
def collections_api(request: HttpRequest) -> JsonResponse:
    _, err = authorize_api_request(request)
    if err is not None:
        return err
    get_engine()
    grouped = list(
        IndexedDocument.objects.values("collection")
        .annotate(
            documents=Count("id"),
            pages=Sum("page_count"),
            visual_regions=Sum("visual_region_count"),
            entities=Sum("entity_count"),
        )
        .order_by("collection")
    )
    return JsonResponse({"collections": grouped})


@csrf_exempt
@require_POST
def collection_clear_api(request: HttpRequest, collection: str) -> JsonResponse:
    _, err = authorize_api_request(request, requested_collection=collection)
    if err is not None:
        return err
    removed_count = clear_collection_and_sync(collection)
    return JsonResponse({"cleared_collection": collection, "removed_documents": removed_count, "stats": get_engine().stats()})


@require_http_methods(["GET", "POST"])
@csrf_exempt
def eval_summary_api(request: HttpRequest) -> JsonResponse:
    rerun = request.method == "POST" or request.GET.get("run", "").lower() in ("1", "true", "yes")
    if rerun:
        try:
            top_k = _parse_int_param(request, "top_k", default=5, min_val=1, max_val=10)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        return JsonResponse(run_and_record_benchmark(top_k=top_k))
    latest = BenchmarkRun.objects.first()
    if latest and latest.summary_json:
        return JsonResponse(latest.summary_json)
    disk = _load_disk_eval_summary()
    if disk is not None:
        return JsonResponse(disk)
    return JsonResponse(run_and_record_benchmark(top_k=5))


@require_GET
def serve_page_image(request: HttpRequest, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    pages_dir = Path(django_settings.DATA_DIR) / "pages"
    target = pages_dir / safe_name
    if not target.exists():
        raise Http404("Rendered page image not found")
    return FileResponse(target.open("rb"), content_type="image/png")


def _load_disk_eval_summary() -> dict[str, Any] | None:
    eval_json = Path(django_settings.BASE_DIR) / "evals" / "results" / "latest_eval.json"
    if eval_json.exists():
        return json.loads(eval_json.read_text(encoding="utf-8"))
    return None
