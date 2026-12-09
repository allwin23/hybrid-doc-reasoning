"""
PageIndex-inspired hierarchical tree construction and beam navigation adapter.

References `upstream/PageIndex/pageindex/page_index_md.py` (`extract_nodes_from_markdown`,
`tree_thinning_for_index`, `build_tree_from_nodes`) while preserving section breadcrumbs
and page ranges for verifiable structural citations without arbitrary flat chunking.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from retrieval_engine.adapters.base import (
    BaseRetrieverAdapter,
    compute_idf,
    cosine_similarity,
    hashed_embedding,
    lexical_overlap_score,
    tokenize,
)
from retrieval_engine.models import DocumentRecord, EvidenceItem, TreeNode

_HEADER_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def build_markdown_tree(doc_id: str, page_texts: list[tuple[int, str]], min_tokens: int = 18) -> list[TreeNode]:
    """
    Build a PageIndex-style hierarchical TreeNode forest from multi-page text/markdown.

    Tracks page_start / page_end across headings and applies lightweight leaf coalescing
    analogous to `tree_thinning_for_index`.
    """
    flat_nodes: list[dict] = []
    in_code_block = False

    for page_num, raw_text in page_texts:
        lines = raw_text.splitlines()
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if not stripped:
                continue
            if not in_code_block:
                match = _HEADER_RE.match(stripped)
                if match:
                    level = len(match.group(1))
                    title = match.group(2).strip()
                    flat_nodes.append(
                        {
                            "title": title,
                            "level": level,
                            "page_start": page_num,
                            "page_end": page_num,
                            "lines": [],
                        }
                    )
                    continue
            if not flat_nodes:
                flat_nodes.append(
                    {
                        "title": "Document Overview",
                        "level": 1,
                        "page_start": page_num,
                        "page_end": page_num,
                        "lines": [],
                    }
                )
            flat_nodes[-1]["lines"].append(line)
            flat_nodes[-1]["page_end"] = max(flat_nodes[-1]["page_end"], page_num)

    # Convert flat sections into nested TreeNodes with breadcrumbs
    stack: list[tuple[TreeNode, int]] = []
    roots: list[TreeNode] = []

    for idx, item in enumerate(flat_nodes, start=1):
        body = "\n".join(item["lines"]).strip()
        tok_count = len(tokenize(body, keep_stopwords=True))
        level = item["level"]
        while stack and stack[-1][1] >= level:
            stack.pop()
        breadcrumb_parts = [s[0].title for s in stack] + [item["title"]]
        breadcrumb = " > ".join(breadcrumb_parts)
        summary = _summarize_section(item["title"], body)
        node = TreeNode(
            node_id=f"{doc_id}:sec:{idx:04d}",
            doc_id=doc_id,
            title=item["title"],
            level=level,
            breadcrumb=breadcrumb,
            page_start=item["page_start"],
            page_end=item["page_end"],
            summary=summary,
            text=body,
            token_count=tok_count,
            children=[],
        )
        if not stack:
            roots.append(node)
        else:
            parent_node, _ = stack[-1]
            parent_node.children.append(node)
            parent_node.page_end = max(parent_node.page_end, node.page_end)
        stack.append((node, level))

    _coalesce_thin_leaves(roots, min_tokens=min_tokens)
    return roots


def _summarize_section(title: str, body: str) -> str:
    if not body:
        return title
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body) if s.strip()]
    preview = " ".join(sentences[:2])
    return preview[:280] if preview else title


def _coalesce_thin_leaves(nodes: list[TreeNode], min_tokens: int) -> None:
    """Propagate child text summaries upward for very short parent headers (PageIndex thinning)."""
    for node in nodes:
        if node.children:
            _coalesce_thin_leaves(node.children, min_tokens=min_tokens)
            if node.token_count < min_tokens:
                child_snippets = [f"{c.title}: {c.summary}" for c in node.children[:3] if c.summary]
                if child_snippets and not node.summary:
                    node.summary = " | ".join(child_snippets)[:300]


def iter_tree_nodes(nodes: Iterable[TreeNode]) -> Iterable[TreeNode]:
    for node in nodes:
        yield node
        yield from iter_tree_nodes(node.children)


class TreeRetrieverAdapter(BaseRetrieverAdapter):
    """Hierarchical tree/outline navigator using top-down beam traversal."""

    strategy_name = "tree"

    def __init__(self, beam_width: int = 3) -> None:
        self.beam_width = beam_width
        self._doc_trees: dict[str, list[TreeNode]] = {}
        self._doc_titles: dict[str, str] = {}
        self._node_features: dict[str, dict] = {}
        self._idf: dict[str, float] = {}

    def index(self, documents: list[DocumentRecord]) -> None:
        self._doc_trees = {}
        self._doc_titles = {}
        self._node_features = {}
        all_token_lists: list[list[str]] = []

        for doc in documents:
            self._doc_titles[doc.doc_id] = doc.title
            self._doc_trees[doc.doc_id] = doc.tree
            for node in iter_tree_nodes(doc.tree):
                subtree_text = self._collect_subtree_preview(node)
                header_tokens = tokenize(f"{doc.title} {node.breadcrumb} {node.title}")
                body_tokens = tokenize(f"{node.summary} {node.text} {subtree_text}")
                combined = header_tokens + body_tokens
                all_token_lists.append(combined)
                self._node_features[node.node_id] = {
                    "node": node,
                    "doc_title": doc.title,
                    "header_tokens": header_tokens,
                    "body_tokens": body_tokens,
                    "combined_tokens": combined,
                    "vec": hashed_embedding(f"{node.breadcrumb} {node.summary} {node.text}"),
                }

        self._idf = compute_idf(all_token_lists)

    def _collect_subtree_preview(self, node: TreeNode, depth: int = 0) -> str:
        if depth >= 2 or not node.children:
            return ""
        parts = [f"{c.title} {c.summary}" for c in node.children]
        for child in node.children:
            sub = self._collect_subtree_preview(child, depth + 1)
            if sub:
                parts.append(sub)
        return " ".join(parts)

    def _score_node(self, node: TreeNode, q_tokens: list[str], q_vec) -> float:
        feat = self._node_features[node.node_id]
        header_lex = lexical_overlap_score(q_tokens, feat["header_tokens"], self._idf)
        body_lex = lexical_overlap_score(q_tokens, feat["body_tokens"], self._idf)
        combined_lex = lexical_overlap_score(q_tokens, feat["combined_tokens"], self._idf)
        sem = max(0.0, cosine_similarity(q_vec, feat["vec"]))
        return 0.34 * header_lex + 0.36 * body_lex + 0.15 * combined_lex + 0.15 * sem

    def retrieve(self, query: str, top_k: int = 5) -> list[EvidenceItem]:
        if not self._node_features:
            return []

        q_tokens = tokenize(query)
        q_vec = hashed_embedding(query)
        candidates: list[tuple[float, TreeNode, list[str]]] = []

        # Top-down PageIndex-style tree beam search per document
        for _doc_id, roots in self._doc_trees.items():
            frontier: list[tuple[TreeNode, float, list[str]]] = []
            for root in roots:
                s = self._score_node(root, q_tokens, q_vec)
                frontier.append((root, s, [root.title]))
            frontier.sort(key=lambda x: x[1], reverse=True)
            frontier = frontier[: max(self.beam_width, 2)]

            visited: set[str] = set()
            while frontier:
                next_frontier: list[tuple[TreeNode, float, list[str]]] = []
                for node, parent_score, path in frontier:
                    if node.node_id in visited:
                        continue
                    visited.add(node.node_id)
                    own_score = self._score_node(node, q_tokens, q_vec)
                    # Blend hierarchical path relevance with own section content
                    effective = 0.72 * own_score + 0.28 * parent_score if len(path) > 1 else own_score
                    # Prefer content-bearing leaf/subsection nodes slightly over empty container headers
                    if node.text.strip():
                        effective += 0.04
                    candidates.append((effective, node, path))
                    for child in node.children:
                        child_path = path + [child.title]
                        next_frontier.append((child, effective, child_path))
                next_frontier.sort(key=lambda x: x[1], reverse=True)
                frontier = next_frontier[: max(self.beam_width + 2, 4)]

        candidates.sort(key=lambda x: x[0], reverse=True)
        results: list[EvidenceItem] = []
        seen_ids: set[str] = set()
        for score, node, path in candidates:
            if node.node_id in seen_ids:
                continue
            seen_ids.add(node.node_id)
            snippet = node.text.strip() or node.summary
            if len(snippet) > 480:
                snippet = snippet[:477].rstrip() + "..."
            results.append(
                EvidenceItem(
                    evidence_id=f"tree-{len(results) + 1}-{node.node_id}",
                    strategy="tree",
                    doc_id=node.doc_id,
                    doc_title=self._doc_titles.get(node.doc_id, node.doc_id),
                    page_number=node.page_start,
                    section_id=node.node_id,
                    section_breadcrumb=node.breadcrumb,
                    score=round(float(score), 4),
                    raw_score=round(float(score), 4),
                    snippet=f"[{node.breadcrumb}] {snippet}",
                    metadata={
                        "page_start": node.page_start,
                        "page_end": node.page_end,
                        "level": node.level,
                        "tree_path": path,
                    },
                )
            )
            if len(results) >= top_k:
                break
        return results
