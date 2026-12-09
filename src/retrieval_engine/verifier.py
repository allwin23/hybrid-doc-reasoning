"""Post-retrieval citation verification and answer grounding validator."""

from __future__ import annotations

import re

from retrieval_engine.adapters.base import tokenize
from retrieval_engine.models import (
    Citation,
    CitationVerificationItem,
    DocumentRecord,
    VerificationSummary,
)

_INLINE_CITE_RE = re.compile(r"\[(C\d+)\]")


def verify_citations(
    answer: str,
    citations: list[Citation],
    documents: dict[str, DocumentRecord],
) -> VerificationSummary:
    """Verify every citation against the canonical DocumentRecord index and inline answer markers."""
    cited_ids = set(_INLINE_CITE_RE.findall(answer))
    known_ids = {c.citation_id for c in citations}
    dangling_markers = sorted(cited_ids - known_ids)

    items: list[CitationVerificationItem] = []
    verified_count = 0

    # Build undirected edge pair set across corpus for graph_path verification
    known_edge_pairs: set[tuple[str, str]] = set()
    for d in documents.values():
        for edge in d.edges:
            s, t = edge.source.lower(), edge.target.lower()
            known_edge_pairs.add((s, t))
            known_edge_pairs.add((t, s))

    for cit in citations:
        doc = documents.get(cit.doc_id)
        if doc is None:
            items.append(
                CitationVerificationItem(
                    citation_id=cit.citation_id,
                    doc_id=cit.doc_id,
                    page_number=cit.page_number,
                    verified=False,
                    page_in_bounds=False,
                    excerpt_overlap=0.0,
                    region_valid=False,
                    graph_path_valid=False,
                    reason="Document not found in index.",
                )
            )
            continue

        page_in_bounds = 1 <= cit.page_number <= doc.page_count
        page_obj = next((p for p in doc.pages if p.page_number == cit.page_number), None)
        page_tokens = set(tokenize(page_obj.raw_text)) if page_obj else set()

        region_valid = True
        if cit.visual_region_id:
            region = next(
                (
                    vr
                    for vr in doc.visual_regions
                    if vr.region_id == cit.visual_region_id and vr.page_number == cit.page_number
                ),
                None,
            )
            region_valid = region is not None
            if region is not None:
                region_tokens = set(tokenize(f"{region.title} {' '.join(region.headers)}"))
                for row in region.rows:
                    region_tokens.update(tokenize(" ".join(row)))
                page_tokens = page_tokens | region_tokens

        graph_path_valid = True
        if len(cit.graph_path) >= 3:
            entities_in_path = [p for p in cit.graph_path if not (p.startswith("[") and p.endswith("]"))]
            for a, b in zip(entities_in_path, entities_in_path[1:], strict=False):
                if (a.lower(), b.lower()) not in known_edge_pairs:
                    # Allow co-occurrence edges produced by HippoRAG on the same document
                    if "[CO_OCCURS]" not in cit.graph_path:
                        graph_path_valid = False
                        break

        # Strip bracketed metadata prefix and graph edge arrow tokens before checking source overlap
        clean_excerpt = re.sub(r"^\[[^\]]+\]\s*", "", cit.excerpt)
        clean_excerpt = re.sub(r"--\[[^\]]+\]-->", " ", clean_excerpt)
        excerpt_tokens = set(tokenize(clean_excerpt))
        # Graph/HippoRAG citations may span multiple pages; also allow doc-wide entity/edge evidence
        doc_wide_tokens = set(page_tokens)
        if cit.graph_path:
            for p in doc.pages:
                doc_wide_tokens.update(tokenize(p.raw_text))
        if excerpt_tokens:
            overlap = len(excerpt_tokens & doc_wide_tokens) / len(excerpt_tokens)
        else:
            overlap = 0.0

        is_verified = page_in_bounds and region_valid and graph_path_valid and overlap >= 0.45
        if is_verified:
            verified_count += 1
            reason = "Verified against indexed page and structured provenance."
        elif not page_in_bounds:
            reason = f"Page {cit.page_number} out of bounds (1..{doc.page_count})."
        elif not region_valid:
            reason = f"Visual region `{cit.visual_region_id}` missing on page {cit.page_number}."
        elif not graph_path_valid:
            reason = "Graph path contains unverified entity edge."
        else:
            reason = f"Low source overlap ({overlap:.2f})."

        items.append(
            CitationVerificationItem(
                citation_id=cit.citation_id,
                doc_id=cit.doc_id,
                page_number=cit.page_number,
                verified=is_verified,
                page_in_bounds=page_in_bounds,
                excerpt_overlap=round(overlap, 4),
                region_valid=region_valid,
                graph_path_valid=graph_path_valid,
                reason=reason,
            )
        )

    total = len(citations)
    grounding_score = (verified_count / total) if total > 0 else 0.0
    if dangling_markers:
        grounding_score = max(0.0, grounding_score - 0.2 * len(dangling_markers))

    return VerificationSummary(
        total_citations=total,
        verified_citations=verified_count,
        dangling_markers=dangling_markers,
        grounding_score=round(grounding_score, 4),
        items=items,
    )
