"""
Weighted Reciprocal Rank Fusion (RRF), citation grounding, and answer synthesis.
"""

from __future__ import annotations

import logging
import os
import re

import httpx

from retrieval_engine.adapters.base import tokenize
from retrieval_engine.models import Citation, EvidenceItem, RoutingDecision

logger = logging.getLogger(__name__)


def fuse_evidence(
    ranked_lists: dict[str, list[EvidenceItem]],
    routing: RoutingDecision,
    top_k: int = 6,
    rrf_k: int = 20,
) -> list[EvidenceItem]:
    """
    Combine adapter outputs using weighted Reciprocal Rank Fusion + normalized score blend.

    Deduplicates overlapping `(doc_id, page_number, section_or_region)` items while
    retaining combined graph paths, tree breadcrumbs, and visual region bounding boxes.
    """
    merged: dict[tuple[str, int, str], dict] = {}

    for strategy, items in ranked_lists.items():
        weight = routing.weights.get(strategy, 0.0)
        if weight <= 0.0 or not items:
            continue
        for rank, item in enumerate(items, start=1):
            anchor = item.visual_region_id or item.section_id or item.evidence_id
            key = (item.doc_id, item.page_number, anchor)
            rrf_contrib = weight * (1.0 / (rrf_k + rank))
            score_contrib = weight * item.score
            if key not in merged:
                merged[key] = {
                    "item": item.model_copy(deep=True),
                    "fused_score": rrf_contrib + 0.5 * score_contrib,
                    "strategies": {strategy},
                    "snippets": [item.snippet],
                }
            else:
                slot = merged[key]
                slot["fused_score"] += rrf_contrib + 0.5 * score_contrib
                slot["strategies"].add(strategy)
                if item.snippet not in slot["snippets"]:
                    if item.strategy in ("tree", "visual") and slot["item"].strategy == "graph":
                        slot["snippets"].insert(0, item.snippet)
                    else:
                        slot["snippets"].append(item.snippet)
                existing: EvidenceItem = slot["item"]
                if not existing.graph_path and item.graph_path:
                    existing.graph_path = item.graph_path
                if not existing.visual_region_id and item.visual_region_id:
                    existing.visual_region_id = item.visual_region_id
                    existing.bbox = item.bbox
                    existing.image_url = item.image_url
                if (not existing.section_breadcrumb or existing.section_breadcrumb.startswith("Page ")) and item.section_breadcrumb:
                    existing.section_breadcrumb = item.section_breadcrumb

    fused_items: list[EvidenceItem] = []
    for slot in merged.values():
        item: EvidenceItem = slot["item"]
        # Cross-adapter corroboration bonus when multiple retrieval views agree on the same anchor
        corroboration = 0.04 * max(0, len(slot["strategies"]) - 1)
        visual_boost = 0.06 if (item.visual_region_id and routing.weights.get("visual", 0.0) >= 0.24) else 0.0
        item.score = round(float(slot["fused_score"] + corroboration + visual_boost), 4)
        item.metadata["contributing_strategies"] = sorted(slot["strategies"])
        if len(slot["snippets"]) > 1:
            item.snippet = " | ".join(slot["snippets"][:2])
        fused_items.append(item)

    fused_items.sort(key=lambda x: x.score, reverse=True)
    return fused_items[:top_k]


def build_citations(evidence: list[EvidenceItem], max_citations: int = 5) -> list[Citation]:
    """Attach verifiable `[C1]..[Ck]` citations preserving exact doc/page/section/bbox/graph provenance."""
    citations: list[Citation] = []
    for idx, item in enumerate(evidence[:max_citations], start=1):
        excerpt = item.snippet.strip()
        if len(excerpt) > 900:
            excerpt = excerpt[:897].rstrip() + "..."
        citations.append(
            Citation(
                citation_id=f"C{idx}",
                doc_id=item.doc_id,
                doc_title=item.doc_title or item.doc_id,
                page_number=item.page_number,
                section_breadcrumb=item.section_breadcrumb,
                visual_region_id=item.visual_region_id,
                bbox=item.bbox,
                graph_path=item.graph_path,
                image_url=item.image_url,
                excerpt=excerpt,
                strategy=",".join(item.metadata.get("contributing_strategies", [item.strategy])),
            )
        )
    return citations


def synthesize_answer(
    query: str,
    citations: list[Citation],
    retrieval_mode: str = "local",
    openai_api_key: str | None = None,
    openai_base_url: str | None = None,
    openai_model: str = "gpt-4o-mini",
) -> tuple[str, int]:
    """
    Synthesize a strictly grounded answer from retrieved citations.

    Uses an OpenAI-compatible endpoint when `retrieval_mode == 'openai_compatible'`
    and `openai_api_key` is present; otherwise runs deterministic sentence/fact grounding.
    Returns `(answer_text, estimated_tokens)`.
    """
    if not citations:
        return "No relevant grounded evidence was found in the indexed corpus for this query.", 18

    if retrieval_mode == "openai_compatible" and (openai_api_key or os.getenv("OPENAI_API_KEY")):
        llm_out = _try_llm_synthesis(
            query=query,
            citations=citations,
            api_key=openai_api_key or os.getenv("OPENAI_API_KEY", ""),
            base_url=openai_base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1",
            model=openai_model,
        )
        if llm_out:
            return llm_out

    q_tokens = set(tokenize(query))
    lines: list[str] = []
    used_facts: set[str] = set()

    for cit in citations:
        best_fact = _select_best_fact(cit.excerpt, q_tokens)
        stripped_for_dedup = re.sub(r"^\[[^\]]+\]\s*", "", best_fact).strip()
        norm = re.sub(r"\s+", " ", stripped_for_dedup.lower()).strip()
        if not norm or norm in used_facts:
            continue
        used_facts.add(norm)
        loc_parts = [f"{cit.doc_id} p.{cit.page_number}"]
        if cit.section_breadcrumb:
            loc_parts.append(cit.section_breadcrumb)
        if cit.visual_region_id:
            loc_parts.append(f"region:{cit.visual_region_id}")
        if cit.graph_path:
            loc_parts.append("path:" + " ".join(cit.graph_path))
        lines.append(f"- {best_fact} [{cit.citation_id}] ({'; '.join(loc_parts)})")

    answer = "\n".join(lines)
    est_tokens = _estimate_tokens(query) + sum(_estimate_tokens(c.excerpt) for c in citations) + _estimate_tokens(answer)
    return answer, est_tokens


def _select_best_fact(excerpt: str, q_tokens: set[str]) -> str:
    segments = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+|\s*\|\s*", excerpt) if s.strip()]
    if not segments:
        return excerpt
    if len(segments) == 1:
        return segments[0]
    scored: list[tuple[int, str]] = []
    for seg in segments:
        seg_toks = set(tokenize(seg))
        overlap = len(q_tokens & seg_toks)
        scored.append((overlap, seg))
    scored.sort(key=lambda x: x[0], reverse=True)
    top_two = [s for _, s in scored[:2]]
    return " ".join(top_two)


def _estimate_tokens(text: str) -> int:
    return max(1, int(len(text.split()) * 1.35))


def _try_llm_synthesis(
    query: str,
    citations: list[Citation],
    api_key: str,
    base_url: str,
    model: str,
) -> tuple[str, int] | None:
    context_blocks = "\n".join(
        f"[{c.citation_id}] ({c.doc_id} p.{c.page_number} | {c.section_breadcrumb}): {c.excerpt}"
        for c in citations
    )
    prompt = (
        "Answer the question strictly using ONLY the numbered evidence below. "
        "Cite every claim inline with [C1], [C2], etc.\n\n"
        f"Question: {query}\n\nEvidence:\n{context_blocks}"
    )
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return None
            msg = choices[0].get("message") or {}
            text = (msg.get("content") or "").strip()
            if not text:
                return None
            usage = data.get("usage") or {}
            total_tokens = int(usage.get("total_tokens") or (_estimate_tokens(prompt) + _estimate_tokens(text)))
            return text, total_tokens
    except Exception as exc:
        logger.debug("LLM synthesis fallback to deterministic grounding: %s", exc)
        return None
