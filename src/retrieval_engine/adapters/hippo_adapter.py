"""
HippoRAG-inspired Personalized PageRank (PPR) associative memory adapter.

References `upstream/HippoRAG/src/hipporag/HippoRAG.py` (`graph_search_with_fact_entities`,
`rerank_facts`, `run_ppr`):
- Constructs an undirected heterogeneous graph of Entity/Phrase nodes and Passage/Section nodes.
- Links OpenIE-style entity triples, bipartite entity-to-passage co-occurrence edges, and
  synonymy edges between lexically/semantically similar entities.
- Applies hub-dampened fact linking (`fact_score / entity_passage_degree`) plus dense
  passage priors (`passage_node_weight=0.05`) as the personalization vector for PPR.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import networkx as nx
import numpy as np

from retrieval_engine.adapters.base import (
    BaseRetrieverAdapter,
    compute_idf,
    cosine_similarity,
    hashed_embedding,
    lexical_overlap_score,
    tokenize,
)
from retrieval_engine.adapters.tree_adapter import iter_tree_nodes
from retrieval_engine.models import DocumentRecord, EvidenceItem
from retrieval_engine.normalizer import entity_in_query


class HippoRAGRetrieverAdapter(BaseRetrieverAdapter):
    """Hippocampal associative memory retriever using Personalized PageRank over entities & passages."""

    strategy_name = "hippo"

    def __init__(
        self,
        damping: float = 0.55,
        linking_top_k: int = 8,
        passage_node_weight: float = 0.05,
        synonymy_threshold: float = 0.88,
    ) -> None:
        self.damping = damping
        self.linking_top_k = linking_top_k
        self.passage_node_weight = passage_node_weight
        self.synonymy_threshold = synonymy_threshold

        self.graph: nx.Graph = nx.Graph()
        self._doc_titles: dict[str, str] = {}
        self._passages: dict[str, dict[str, Any]] = {}
        self._entities: dict[str, dict[str, Any]] = {}
        self._ent_to_passages: dict[str, set[str]] = defaultdict(set)
        self._facts: list[dict[str, Any]] = []
        self._idf: dict[str, float] = {}

    def index(self, documents: list[DocumentRecord]) -> None:
        self.graph = nx.Graph()
        self._doc_titles = {}
        self._passages = {}
        self._entities = {}
        self._ent_to_passages = defaultdict(set)
        self._facts = []
        token_lists: list[list[str]] = []

        for doc in documents:
            self._doc_titles[doc.doc_id] = doc.title

            # Build passage nodes from hierarchical tree sections (falling back to pages)
            section_nodes = [n for n in iter_tree_nodes(doc.tree) if n.text.strip()]
            if section_nodes:
                for sec in section_nodes:
                    p_key = f"p:{sec.node_id}"
                    text = f"{sec.breadcrumb}\n{sec.text}".strip()
                    toks = tokenize(text)
                    token_lists.append(toks)
                    self._passages[p_key] = {
                        "doc_id": doc.doc_id,
                        "doc_title": doc.title,
                        "page_number": sec.page_start,
                        "section_id": sec.node_id,
                        "section_breadcrumb": sec.breadcrumb,
                        "text": sec.text.strip(),
                        "tokens": toks,
                        "vec": hashed_embedding(text),
                    }
                    self.graph.add_node(p_key, kind="passage")
            else:
                for page in doc.pages:
                    p_key = f"p:{doc.doc_id}:page:{page.page_number}"
                    toks = tokenize(page.raw_text)
                    token_lists.append(toks)
                    self._passages[p_key] = {
                        "doc_id": doc.doc_id,
                        "doc_title": doc.title,
                        "page_number": page.page_number,
                        "section_id": "",
                        "section_breadcrumb": f"Page {page.page_number}",
                        "text": page.raw_text,
                        "tokens": toks,
                        "vec": hashed_embedding(page.raw_text),
                    }
                    self.graph.add_node(p_key, kind="passage")

            # Index entities and bipartite entity <-> passage edges
            for ent in doc.entities:
                e_key = f"e:{ent.name.lower()}"
                if e_key not in self._entities:
                    self._entities[e_key] = {
                        "name": ent.name,
                        "vec": hashed_embedding(ent.name, dim=128),
                    }
                    self.graph.add_node(e_key, kind="entity", label=ent.name)
                p_key = self._resolve_passage_key(doc.doc_id, ent.section_id, ent.page_number)
                if p_key:
                    self._ent_to_passages[e_key].add(p_key)
                    self.graph.add_edge(e_key, p_key, weight=1.0, kind="mentions")

            # Index OpenIE-style fact triples (source, relation, target)
            for edge in doc.edges:
                if edge.source == edge.target:
                    continue
                src_key = f"e:{edge.source.lower()}"
                tgt_key = f"e:{edge.target.lower()}"
                for ek, name in ((src_key, edge.source), (tgt_key, edge.target)):
                    if ek not in self._entities:
                        self._entities[ek] = {
                            "name": name,
                            "vec": hashed_embedding(name, dim=128),
                        }
                        self.graph.add_node(ek, kind="entity", label=name)
                self.graph.add_edge(src_key, tgt_key, weight=max(0.5, float(edge.weight)), kind=edge.relation)

                p_key = self._resolve_passage_key(doc.doc_id, edge.section_id, edge.page_number)
                if p_key:
                    self._ent_to_passages[src_key].add(p_key)
                    self._ent_to_passages[tgt_key].add(p_key)
                    self.graph.add_edge(src_key, p_key, weight=1.0, kind="mentions")
                    self.graph.add_edge(tgt_key, p_key, weight=1.0, kind="mentions")

                rel_words = edge.relation.replace("_", " ").lower()
                fact_str = f"{edge.source} {rel_words} {edge.target} {edge.evidence}"
                f_toks = tokenize(fact_str)
                token_lists.append(f_toks)
                self._facts.append(
                    {
                        "source": edge.source,
                        "relation": edge.relation,
                        "target": edge.target,
                        "src_key": src_key,
                        "tgt_key": tgt_key,
                        "evidence": edge.evidence,
                        "tokens": f_toks,
                        "vec": hashed_embedding(fact_str),
                    }
                )

        # Link passages that contain entity names in raw text when section_id wasn't bound
        for p_key, p_data in self._passages.items():
            p_lower = p_data["text"].lower()
            for e_key, e_data in self._entities.items():
                if e_data["name"].lower() in p_lower:
                    self._ent_to_passages[e_key].add(p_key)
                    if not self.graph.has_edge(e_key, p_key):
                        self.graph.add_edge(e_key, p_key, weight=0.9, kind="mentions")

        # Add HippoRAG-style synonymy edges between entities sharing tokens and high embedding similarity
        ent_keys = list(self._entities.keys())
        ent_toks = {ek: set(tokenize(self._entities[ek]["name"])) for ek in ent_keys}
        for i in range(len(ent_keys)):
            for j in range(i + 1, len(ent_keys)):
                ek1, ek2 = ent_keys[i], ent_keys[j]
                if not (ent_toks[ek1] & ent_toks[ek2]):
                    continue
                sim = cosine_similarity(self._entities[ek1]["vec"], self._entities[ek2]["vec"])
                if sim >= self.synonymy_threshold and not self.graph.has_edge(ek1, ek2):
                    self.graph.add_edge(ek1, ek2, weight=float(sim), kind="synonym")

        self._idf = compute_idf(token_lists)

    def _resolve_passage_key(self, doc_id: str, section_id: str, page_number: int) -> str | None:
        if section_id and f"p:{section_id}" in self._passages:
            return f"p:{section_id}"
        for pk, pdata in self._passages.items():
            if pdata["doc_id"] == doc_id and pdata["page_number"] == page_number:
                return pk
        for pk, pdata in self._passages.items():
            if pdata["doc_id"] == doc_id:
                return pk
        return None

    def retrieve(self, query: str, top_k: int = 5) -> list[EvidenceItem]:
        if not self._passages or self.graph.number_of_nodes() == 0:
            return []

        q_tokens = tokenize(query)
        q_vec = hashed_embedding(query)

        # 1. Fact scoring & hub-dampened phrase reset weights (HippoRAG Eq. 1)
        phrase_accum: dict[str, list[float]] = defaultdict(list)
        top_facts_for_log: list[dict[str, Any]] = []
        q_lower = query.lower()
        if self._facts:
            scored_facts: list[tuple[float, dict[str, Any]]] = []
            for fact in self._facts:
                triple_toks = tokenize(f"{fact['source']} {fact['relation'].replace('_', ' ')} {fact['target']}")
                triple_lex = lexical_overlap_score(q_tokens, triple_toks, self._idf)
                ev_lex = lexical_overlap_score(q_tokens, fact["tokens"], self._idf)
                sem = max(0.0, cosine_similarity(q_vec, fact["vec"]))
                entity_anchor = 0.22 if (
                    entity_in_query(fact["source"], query) or entity_in_query(fact["target"], query)
                ) else 0.0
                rel_bonus = 0.0
                if ev_lex > 0.10:
                    if (
                        (fact["relation"] == "OWNED_BY" and any(k in q_lower for k in ("team", "own", "owner", "squad")))
                        or (fact["relation"] in ("ENFORCED_BY", "GOVERNED_BY") and any(k in q_lower for k in ("enforce", "govern", "soc2", "policy")))
                        or (fact["relation"] == "MITIGATED_BY" and any(k in q_lower for k in ("mitigat", "fix", "remediat")))
                    ):
                        rel_bonus = 0.45
                f_score = 0.45 * triple_lex + 0.25 * ev_lex + 0.30 * sem + entity_anchor + rel_bonus
                scored_facts.append((f_score, fact))
            scored_facts.sort(key=lambda item: item[0], reverse=True)
            for f_score, fact in scored_facts[: self.linking_top_k]:
                if f_score <= 0.05:
                    continue
                top_facts_for_log.append(fact)
                for ek, role_mult in ((fact["src_key"], 1.0), (fact["tgt_key"], 1.35 if rel_bonus > 0 else 1.0)):
                    degree = max(1, len(self._ent_to_passages.get(ek, set())))
                    phrase_accum[ek].append((f_score * role_mult) / (degree**0.5))

        # 2. Dense passage retrieval priors
        passage_scores: dict[str, float] = {}
        for pk, pdata in self._passages.items():
            lex = lexical_overlap_score(q_tokens, pdata["tokens"], self._idf)
            sem = max(0.0, cosine_similarity(q_vec, pdata["vec"]))
            passage_scores[pk] = 0.6 * lex + 0.4 * sem

        max_ps = max(passage_scores.values(), default=0.0)
        min_ps = min(passage_scores.values(), default=0.0)
        span = max(1e-9, max_ps - min_ps)

        # 3. Combine entity phrase weights + explicit query entity anchors + passage weights
        reset_map: dict[str, float] = {node: 0.0 for node in self.graph.nodes}
        for ek, vals in phrase_accum.items():
            if ek in reset_map:
                reset_map[ek] = float(np.mean(vals))
        for ek, edata in self._entities.items():
            if entity_in_query(edata["name"], query) and ek in reset_map:
                reset_map[ek] += 0.35 / max(1, len(self._ent_to_passages.get(ek, set()))) ** 0.5
        for pk, raw_s in passage_scores.items():
            norm_s = (raw_s - min_ps) / span if max_ps > min_ps else raw_s
            reset_map[pk] = norm_s * self.passage_node_weight

        total_reset = sum(reset_map.values())
        if total_reset <= 0.0:
            # Uniform fallback over passages when no fact or lexical seed matched
            for pk in self._passages:
                reset_map[pk] = 1.0 / len(self._passages)
        else:
            reset_map = {k: v / total_reset for k, v in reset_map.items()}

        # 4. Run Personalized PageRank on the heterogeneous entity-passage graph (pure NumPy power iteration)
        ppr_scores = _personalized_pagerank_numpy(
            self.graph,
            personalization=reset_map,
            damping=self.damping,
            max_iter=80,
            tol=1e-6,
        )

        # Rank passages by PPR probability blended lightly with normalized DPR
        ranked_passages: list[tuple[float, float, str]] = []
        max_ppr = max((ppr_scores.get(pk, 0.0) for pk in self._passages), default=1e-9) or 1e-9
        for pk in self._passages:
            ppr_val = float(ppr_scores.get(pk, 0.0))
            norm_ppr = ppr_val / max_ppr
            dpr_val = passage_scores.get(pk, 0.0)
            blended = 0.88 * norm_ppr + 0.12 * dpr_val
            ranked_passages.append((blended, ppr_val, pk))

        ranked_passages.sort(key=lambda item: item[0], reverse=True)

        results: list[EvidenceItem] = []
        for idx, (score, ppr_val, pk) in enumerate(ranked_passages[:top_k], start=1):
            pdata = self._passages[pk]
            # Collect top associative entity paths touching this passage
            linked_ents = [
                self._entities[nbr]["name"]
                for nbr in self.graph.neighbors(pk)
                if nbr.startswith("e:") and nbr in self._entities
            ]
            assoc_path = self._build_associative_path(linked_ents, top_facts_for_log)
            snippet = pdata["text"]
            if len(snippet) > 460:
                snippet = snippet[:457].rstrip() + "..."
            results.append(
                EvidenceItem(
                    evidence_id=f"hippo-{idx}-{pk}",
                    strategy="hippo",
                    doc_id=pdata["doc_id"],
                    doc_title=pdata["doc_title"],
                    page_number=pdata["page_number"],
                    section_id=pdata["section_id"],
                    section_breadcrumb=pdata["section_breadcrumb"],
                    graph_path=assoc_path,
                    score=round(float(score), 4),
                    raw_score=round(float(ppr_val), 6),
                    snippet=f"[HippoRAG PPR] {snippet}",
                    metadata={
                        "ppr_score": round(float(ppr_val), 6),
                        "linked_entities": linked_ents[:6],
                    },
                )
            )
        return results

    def _build_associative_path(
        self, linked_ents: list[str], top_facts: list[dict[str, Any]]
    ) -> list[str]:
        linked_lower = {e.lower() for e in linked_ents}
        for fact in top_facts:
            if fact["source"].lower() in linked_lower or fact["target"].lower() in linked_lower:
                return [fact["source"], f"[{fact['relation']}]", fact["target"]]
        if len(linked_ents) >= 2:
            return [linked_ents[0], "[CO_OCCURS]", linked_ents[1]]
        return linked_ents[:1]


def _personalized_pagerank_numpy(
    graph: nx.Graph,
    personalization: dict[str, float],
    damping: float = 0.5,
    max_iter: int = 80,
    tol: float = 1e-6,
) -> dict[str, float]:
    """Dependency-free NumPy power-iteration Personalized PageRank matching HippoRAG damping."""
    nodes = list(graph.nodes)
    n = len(nodes)
    if n == 0:
        return {}
    idx_map = {node: i for i, node in enumerate(nodes)}
    adj = np.zeros((n, n), dtype=np.float64)
    for u, v, data in graph.edges(data=True):
        w = max(0.0, float(data.get("weight", 1.0)))
        iu, iv = idx_map[u], idx_map[v]
        adj[iu, iv] += w
        if iu != iv:
            adj[iv, iu] += w

    row_sums = adj.sum(axis=1, keepdims=True)
    dangling = (row_sums[:, 0] <= 0.0)
    transition = np.divide(adj, row_sums, out=np.zeros_like(adj), where=row_sums > 0.0)

    p = np.array([max(0.0, float(personalization.get(node, 0.0))) for node in nodes], dtype=np.float64)
    p_sum = p.sum()
    if p_sum <= 0.0:
        p = np.full(n, 1.0 / n, dtype=np.float64)
    else:
        p /= p_sum

    rank = p.copy()
    for _ in range(max_iter):
        dangling_mass = float(rank[dangling].sum()) if np.any(dangling) else 0.0
        next_rank = damping * (rank @ transition + dangling_mass * p) + (1.0 - damping) * p
        if np.abs(next_rank - rank).sum() < tol:
            rank = next_rank
            break
        rank = next_rank

    return {node: float(rank[i]) for i, node in enumerate(nodes)}
