"""
ColPali / multi-modal-rag-with-colpali inspired visual page & layout region retriever.

References `upstream/multi-modal-rag-with-colpali/modules/colpali_inference` and
`modules/agent/src/agent/document_retriever.py`:
- Models each page and visual region (`table`, `chart`, `multi_column`, `figure`)
  as a set of structured visual patch vectors (layout headers, row-column cell tuples,
  chart series points, and spatial bounding boxes).
- Computes late-interaction MaxSim (`sum_q max_p sim(q, p)`) locally on CPU without
  requiring a CUDA vLLM sidecar, while preserving an optional remote ColPali/Qdrant
  HTTP client hook when `COLPALI_INFERENCE_ENDPOINT` and `QDRANT_ENDPOINT` are set.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
import numpy as np

from retrieval_engine.adapters.base import (
    BaseRetrieverAdapter,
    compute_idf,
    hashed_embedding,
    lexical_overlap_score,
    tokenize,
)
from retrieval_engine.models import DocumentRecord, EvidenceItem, VisualRegion

logger = logging.getLogger(__name__)


def _region_to_patches(region: VisualRegion, doc_title: str) -> list[str]:
    """Decompose a visual region into structured 2D layout patches preserving row/column binding."""
    patches: list[str] = [
        f"layout {region.region_type} page {region.page_number} {doc_title} {region.title}"
    ]
    if region.headers:
        patches.append(f"{region.title} headers: {' | '.join(region.headers)}")
    for r_idx, row in enumerate(region.rows):
        if region.headers and len(region.headers) == len(row):
            paired = ", ".join(f"{h}={val}" for h, val in zip(region.headers, row, strict=True))
            patches.append(f"{region.title} row {r_idx + 1}: {paired}")
        else:
            patches.append(f"{region.title} row {r_idx + 1}: {' | '.join(row)}")
    for series_name, points in region.series.items():
        if isinstance(points, dict):
            kv = ", ".join(f"{k}={v}" for k, v in points.items())
            patches.append(f"{region.title} chart series {series_name}: {kv}")
        else:
            patches.append(f"{region.title} chart series {series_name}: {points}")
    if region.raw_text:
        for line in region.raw_text.splitlines():
            clean = line.strip()
            if clean:
                patches.append(f"{region.title}: {clean}")
    return patches


def format_region_snippet(region: VisualRegion, query_tokens: set[str] | None = None) -> str:
    """Render a layout-faithful snippet for tables, charts, and column blocks, ordering matching rows first."""
    parts = [f"[{region.region_type.upper()} | Page {region.page_number}] {region.title}"]
    if region.headers and region.rows:
        parts.append("Columns: " + " | ".join(region.headers))
        ordered_rows = list(region.rows)
        if query_tokens:
            ordered_rows.sort(
                key=lambda row: len(query_tokens & set(tokenize(" ".join(row)))),
                reverse=True,
            )
        for row in ordered_rows[:8]:
            if len(row) == len(region.headers):
                parts.append(" - " + "; ".join(f"{h}: {v}" for h, v in zip(region.headers, row, strict=True)))
            else:
                parts.append(" - " + " | ".join(row))
    elif region.series:
        for s_name, pts in region.series.items():
            if isinstance(pts, dict):
                pts_str = ", ".join(f"{k}: {v}" for k, v in pts.items())
                parts.append(f" - {s_name}: {pts_str}")
            else:
                parts.append(f" - {s_name}: {pts}")
    if region.raw_text:
        parts.append(region.raw_text[:400])
    return "\n".join(parts)


class VisualRetrieverAdapter(BaseRetrieverAdapter):
    """
    Page-level visual/layout retriever implementing ColPali late-interaction MaxSim
    with optional remote ColPali/Qdrant endpoint delegation.
    """

    strategy_name = "visual"

    def __init__(
        self,
        colpali_endpoint: str | None = None,
        qdrant_endpoint: str | None = None,
        qdrant_collection: str = "colpali-documents",
    ) -> None:
        self.colpali_endpoint = colpali_endpoint or os.getenv("COLPALI_INFERENCE_ENDPOINT") or None
        self.qdrant_endpoint = qdrant_endpoint or os.getenv("QDRANT_ENDPOINT") or None
        self.qdrant_collection = qdrant_collection
        self._regions: list[dict[str, Any]] = []
        self._doc_titles: dict[str, str] = {}
        self._idf: dict[str, float] = {}

    def index(self, documents: list[DocumentRecord]) -> None:
        self._regions = []
        self._doc_titles = {}
        token_lists: list[list[str]] = []

        for doc in documents:
            self._doc_titles[doc.doc_id] = doc.title
            for region in doc.visual_regions:
                patches = _region_to_patches(region, doc.title)
                patch_vecs = np.stack([hashed_embedding(p, dim=192) for p in patches], axis=0)
                all_toks = tokenize(" ".join(patches))
                token_lists.append(all_toks)
                self._regions.append(
                    {
                        "region": region,
                        "doc_title": doc.title,
                        "patches": patches,
                        "patch_vecs": patch_vecs,
                        "tokens": all_toks,
                    }
                )
        self._idf = compute_idf(token_lists)

    def _remote_colpali_search(self, query: str, top_k: int) -> list[dict[str, Any]] | None:
        """
        Optional remote hook matching `microsoft/multi-modal-rag-with-colpali`:
        POST {COLPALI_INFERENCE_ENDPOINT}/embeddings -> query Qdrant collection.
        Returns None cleanly when remote endpoints are unconfigured or unreachable.
        """
        if not (self.colpali_endpoint and self.qdrant_endpoint):
            return None
        try:
            with httpx.Client(timeout=5.0) as client:
                emb_resp = client.post(
                    f"{self.colpali_endpoint.rstrip('/')}/embeddings",
                    json={"queries": [query]},
                )
                emb_resp.raise_for_status()
                embs = emb_resp.json().get("embeddings") or []
                q_emb = embs[0] if embs else None
                if not q_emb:
                    return None
                qdrant_resp = client.post(
                    f"{self.qdrant_endpoint.rstrip('/')}/collections/{self.qdrant_collection}/points/query",
                    json={"query": q_emb, "limit": top_k, "with_payload": True},
                )
                qdrant_resp.raise_for_status()
                result_obj = qdrant_resp.json().get("result") or {}
                return result_obj.get("points") or []
        except Exception as exc:
            logger.debug("Remote ColPali fallback to local MaxSim: %s", exc)
            return None

    def retrieve(self, query: str, top_k: int = 5) -> list[EvidenceItem]:
        if not self._regions:
            return []

        remote_points = self._remote_colpali_search(query, top_k=top_k)
        remote_scores: dict[tuple[str, int], float] = {}
        if remote_points:
            for pt in remote_points:
                if not isinstance(pt, dict):
                    continue
                payload = pt.get("payload") or {}
                source = payload.get("source") or {}
                key = (str(source.get("doc_id", "")), int(source.get("page_number", 0) or 0))
                remote_scores[key] = float(pt.get("score") or 0.0)

        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        q_patch_vecs = np.stack([hashed_embedding(tok, dim=192) for tok in q_tokens], axis=0)

        scored: list[tuple[float, float, dict[str, Any]]] = []
        for entry in self._regions:
            region: VisualRegion = entry["region"]
            # ColPali late-interaction MaxSim: mean over query tokens of max similarity across page patches
            sim_matrix = q_patch_vecs @ entry["patch_vecs"].T
            max_per_q = np.max(sim_matrix, axis=1)
            maxsim = float(np.mean(np.clip(max_per_q, 0.0, 1.0)))

            lex = lexical_overlap_score(q_tokens, entry["tokens"], self._idf)
            # Visual layout-type prior boost when query explicitly asks about tables, charts, or figures
            q_lower = query.lower()
            layout_boost = 0.0
            if region.region_type == "table" and any(w in q_lower for w in ("table", "row", "column", "sla", "latency", "cost", "budget", "matrix", "compare")):
                layout_boost = 0.08
            elif region.region_type == "chart" and any(w in q_lower for w in ("chart", "trend", "quarter", "q1", "q2", "q3", "q4", "figure", "graph", "peak", "growth")):
                layout_boost = 0.08
            elif region.region_type == "multi_column" and any(w in q_lower for w in ("column", "layout", "callout", "checklist", "side-by-side", "tier")):
                layout_boost = 0.06

            remote_bonus = remote_scores.get((region.doc_id, region.page_number), 0.0) * 0.15
            total_score = min(1.0, 0.45 * maxsim + 0.47 * lex + layout_boost + remote_bonus)
            scored.append((total_score, maxsim, entry))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[EvidenceItem] = []
        for score, maxsim, entry in scored[:top_k]:
            region = entry["region"]
            image_url = f"/pages/{region.doc_id}_p{region.page_number}.png" if region.image_path else None
            results.append(
                EvidenceItem(
                    evidence_id=f"visual-{len(results) + 1}-{region.region_id}",
                    strategy="visual",
                    doc_id=region.doc_id,
                    doc_title=entry["doc_title"],
                    page_number=region.page_number,
                    section_id="",
                    section_breadcrumb=f"Page {region.page_number} > {region.title}",
                    visual_region_id=region.region_id,
                    bbox=region.bbox,
                    image_url=image_url,
                    score=round(float(score), 4),
                    raw_score=round(float(maxsim), 4),
                    snippet=format_region_snippet(region, set(q_tokens)),
                    metadata={
                        "region_type": region.region_type,
                        "maxsim_score": round(float(maxsim), 4),
                        "headers": region.headers,
                        "rows_count": len(region.rows),
                    },
                )
            )
        return results
