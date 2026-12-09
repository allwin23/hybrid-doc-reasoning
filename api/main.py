"""
FastAPI service for the Hybrid Document Reasoning Engine.

Endpoints:
- GET  /health        -> Engine status and corpus index statistics
- POST /ingest        -> Ingest file paths, uploaded file, or built-in fixtures
- POST /query         -> Execute routed Tree/Graph/Visual/Baseline retrieval
- GET  /eval/summary  -> Load (or run) Baseline vs. Hybrid evaluation summary
- GET  /              -> Lightweight interactive inspection UI
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from evals.runner import run_evaluation
from retrieval_engine.config import Settings
from retrieval_engine.engine import HybridRetrievalEngine
from retrieval_engine.models import QueryResponse, StrategyName


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


class IngestRequest(BaseModel):
    paths: list[str] = Field(default_factory=list)
    use_fixtures: bool = False
    collection: str = "default"


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1)
    strategy: StrategyName = "auto"
    top_k: int = Field(default=5, ge=1, le=20)
    collection: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    cfg.pages_dir.mkdir(parents=True, exist_ok=True)
    engine = HybridRetrievalEngine(settings=cfg)

    # Auto-bootstrap sample fixtures if corpus is currently empty
    fixtures_docs = _repo_root() / "fixtures" / "docs"
    if engine.stats()["documents"] == 0 and fixtures_docs.exists():
        engine.ingest_paths([fixtures_docs], persist=True)

    app = FastAPI(
        title="Hybrid Document Reasoning Engine",
        version="0.1.0",
        description="Unified PageIndex (Tree) + LightRAG (Graph) + ColPali (Visual-Layout) Retrieval API",
    )
    app.state.engine = engine
    app.state.settings = cfg

    ui_dir = _repo_root() / "ui"
    if ui_dir.exists():
        app.mount("/ui", StaticFiles(directory=str(ui_dir)), name="ui")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> FileResponse:
        index_html = ui_dir / "index.html"
        if not index_html.exists():
            raise HTTPException(status_code=404, detail="UI assets not found")
        return FileResponse(index_html)

    @app.get("/pages/{filename}", include_in_schema=False)
    def serve_page_image(filename: str) -> FileResponse:
        safe_name = Path(filename).name
        target = cfg.pages_dir / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="Rendered page image not found")
        return FileResponse(target, media_type="image/png")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "stats": app.state.engine.stats(),
        }

    @app.get("/health/live")
    def health_live() -> dict[str, str]:
        return {"status": "alive", "framework": "fastapi"}

    @app.delete("/documents/{doc_id}")
    def delete_doc(doc_id: str) -> dict[str, Any]:
        removed = app.state.engine.delete_document(doc_id, persist=True)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Document `{doc_id}` not found.")
        return {"deleted": doc_id, "stats": app.state.engine.stats()}

    @app.post("/ingest")
    def ingest_paths_endpoint(req: IngestRequest) -> dict[str, Any]:
        targets: list[str | Path] = []
        if req.use_fixtures:
            targets.append(_repo_root() / "fixtures" / "docs")
        targets.extend(req.paths)
        if not targets:
            raise HTTPException(status_code=400, detail="Provide `paths` or set `use_fixtures=true`.")
        try:
            docs = app.state.engine.ingest_paths(targets, persist=True, collection=req.collection)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "ingested": [
                {"doc_id": d.doc_id, "title": d.title, "pages": d.page_count, "visual_regions": len(d.visual_regions)}
                for d in docs
            ],
            "stats": app.state.engine.stats(),
        }

    @app.post("/ingest/upload")
    def ingest_upload_endpoint(file: Annotated[UploadFile, File()]) -> dict[str, Any]:
        upload_dir = cfg.data_dir / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(file.filename or "document.md").name
        dest = upload_dir / safe_name
        with dest.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        try:
            docs = app.state.engine.ingest_paths([dest], persist=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "ingested": [{"doc_id": d.doc_id, "title": d.title, "pages": d.page_count} for d in docs],
            "stats": app.state.engine.stats(),
        }

    @app.post("/query", response_model=QueryResponse)
    def query_endpoint(req: QueryRequest) -> QueryResponse:
        return app.state.engine.query(
            req.query,
            strategy=req.strategy,
            top_k=req.top_k,
            collection=req.collection,
        )

    @app.get("/eval/summary")
    def eval_summary(run: bool = Query(default=False, description="Re-run benchmark suite before returning summary")) -> dict[str, Any]:
        eval_json = _repo_root() / "evals" / "results" / "latest_eval.json"
        if run or not eval_json.exists():
            return run_evaluation(data_dir=cfg.data_dir)
        return json.loads(eval_json.read_text(encoding="utf-8"))

    return app


app = create_app()
