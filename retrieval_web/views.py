"""Django views for the interactive workbench, corpus explorer, and JSON REST API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings as django_settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from retrieval_web.models import BenchmarkRun, IndexedDocument, QueryRunLog
from retrieval_web.services import (
    delete_document_and_sync,
    execute_and_log_query,
    get_engine,
    ingest_and_sync,
    run_and_record_benchmark,
)

VALID_STRATEGIES = {"auto", "tree", "graph", "hippo", "visual", "hybrid", "baseline"}
ALLOWED_UPLOAD_EXTENSIONS = {".md", ".markdown", ".txt", ".json", ".pdf"}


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


@require_GET
def workbench(request: HttpRequest) -> HttpResponse:
    engine = get_engine()
    recent_queries = list(QueryRunLog.objects.all()[:8])
    documents = list(IndexedDocument.objects.all())
    latest_bench = BenchmarkRun.objects.first()
    eval_summary = latest_bench.summary_json if latest_bench else _load_disk_eval_summary()
    return render(
        request,
        "retrieval_web/workbench.html",
        {
            "stats": engine.stats(),
            "documents": documents,
            "recent_queries": recent_queries,
            "eval_summary": eval_summary,
        },
    )


@require_GET
def corpus_explorer(request: HttpRequest) -> HttpResponse:
    get_engine()
    documents = list(IndexedDocument.objects.prefetch_related("pages", "tree_nodes", "visual_regions").all())
    return render(
        request,
        "retrieval_web/corpus.html",
        {"documents": documents},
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
            },
        }
    )


@require_GET
def documents_api(request: HttpRequest) -> JsonResponse:
    get_engine()
    docs = [
        {
            "doc_id": d.doc_id,
            "title": d.title,
            "doc_type": d.doc_type,
            "page_count": d.page_count,
            "tree_node_count": d.tree_node_count,
            "visual_region_count": d.visual_region_count,
            "entity_count": d.entity_count,
            "edge_count": d.edge_count,
        }
        for d in IndexedDocument.objects.all()
    ]
    return JsonResponse({"documents": docs})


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


@csrf_exempt
@require_POST
def ingest_api(request: HttpRequest) -> JsonResponse:
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    targets: list[str | Path] = []
    if payload.get("use_fixtures"):
        targets.append(Path(django_settings.BASE_DIR) / "fixtures" / "docs")
    raw_paths = payload.get("paths") or []
    if not isinstance(raw_paths, list):
        return JsonResponse({"error": "`paths` must be a list of file or directory paths."}, status=400)
    targets.extend(raw_paths)

    if not targets:
        return JsonResponse({"error": "Provide `paths` or set `use_fixtures=true`."}, status=400)

    try:
        docs = ingest_and_sync(targets)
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
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"error": "Missing multipart file field `file`."}, status=400)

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
        docs = ingest_and_sync([dest])
    except ValueError as exc:
        if dest.exists():
            dest.unlink()
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(
        {
            "ingested": [{"doc_id": d.doc_id, "title": d.title, "pages": d.page_count} for d in docs],
            "stats": get_engine().stats(),
        }
    )


@csrf_exempt
@require_POST
def query_api(request: HttpRequest) -> JsonResponse:
    try:
        payload = _parse_json_body(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    query_text = str(payload.get("query") or "").strip()
    if not query_text:
        return JsonResponse({"error": "`query` must be a non-empty string."}, status=400)

    strategy = str(payload.get("strategy") or "auto")
    if strategy not in VALID_STRATEGIES:
        return JsonResponse({"error": f"Unsupported strategy `{strategy}`."}, status=400)

    try:
        top_k = int(payload.get("top_k", 5))
    except (TypeError, ValueError):
        return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
    top_k = max(1, min(20, top_k))

    resp = execute_and_log_query(query_text, strategy=strategy, top_k=top_k)  # type: ignore[arg-type]
    return JsonResponse(resp.model_dump(mode="json"))


@require_GET
def history_api(request: HttpRequest) -> JsonResponse:
    try:
        raw_limit = int(request.GET.get("limit", "20"))
    except ValueError:
        return JsonResponse({"error": "`limit` must be an integer."}, status=400)
    limit = max(1, min(50, raw_limit))
    rows = [
        {
            "id": r.id,
            "query": r.query_text,
            "strategy_requested": r.strategy_requested,
            "query_intent": r.query_intent,
            "total_ms": r.total_ms,
            "estimated_tokens": r.estimated_tokens,
            "created_at": r.created_at.isoformat(),
        }
        for r in QueryRunLog.objects.all()[:limit]
    ]
    return JsonResponse({"history": rows})


@require_http_methods(["GET", "POST"])
@csrf_exempt
def eval_summary_api(request: HttpRequest) -> JsonResponse:
    rerun = request.method == "POST" or request.GET.get("run", "").lower() in ("1", "true", "yes")
    if rerun:
        try:
            raw_k = int(request.GET.get("top_k", "5"))
        except ValueError:
            return JsonResponse({"error": "`top_k` must be an integer."}, status=400)
        top_k = max(1, min(10, raw_k))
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
