"""
LightRAG-inspired dual-level knowledge graph retrieval adapter.

Builds a NetworkX MultiDiGraph of extracted entities and typed relations across
documents, supporting local entity neighborhood lookup, global relation traversal,
and multi-hop path discovery with verifiable `(doc_id, page_number, section_id)` provenance.
"""

from __future__ import annotations

import re
from typing import Any

import networkx as nx

from retrieval_engine.adapters.base import (
    BaseRetrieverAdapter,
    compute_idf,
    cosine_similarity,
    hashed_embedding,
    lexical_overlap_score,
    tokenize,
)
from retrieval_engine.models import DocumentRecord, EvidenceItem, GraphEdge, GraphEntity
from retrieval_engine.normalizer import entity_in_query

# Patterns for deterministic cross-sentence relation extraction when ingesting raw Markdown/PDF
_ENTITY_PHRASE_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9]*(?:[-_][A-Za-z0-9.]+)+|[A-Z]{2,}[A-Za-z0-9.-]*|(?:[A-Z][a-z0-9]+\s+){1,3}[A-Z][a-z0-9]+)\b"
)

_LEADING_NOISE_WORDS = frozenset(
    {"On", "In", "The", "This", "That", "During", "Because", "All", "When", "After", "Before", "Detailed", "Quarterly", "For", "From", "With"}
)

_RELATION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdepends on\b|\brelies on\b|\brequires\b", re.I), "DEPENDS_ON"),
    (re.compile(r"\broutes to\b|\bforwards to\b|\bproxies to\b", re.I), "ROUTES_TO"),
    (re.compile(r"\bowned by\b|\bmaintained by\b|\bmanaged by\b", re.I), "OWNED_BY"),
    (re.compile(r"\bmitigated by\b|\bresolved by\b|\bfixed by\b", re.I), "MITIGATED_BY"),
    (re.compile(r"\bcaused by\b|\btriggered by\b", re.I), "CAUSED_BY"),
    (re.compile(r"\bimpacts\b|\baffects\b|\bdegrades\b", re.I), "IMPACTS"),
    (re.compile(r"\bgoverned by\b|\benforced by\b|\bcomplies with\b", re.I), "GOVERNED_BY"),
    (re.compile(r"\breplaces\b|\bsupersedes\b", re.I), "SUPERSEDES"),
    (re.compile(r"\bstored in\b|\bbacked by\b|\bpersisted in\b", re.I), "STORED_IN"),
]


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def extract_graph_from_text(
    doc_id: str,
    page_number: int,
    section_id: str,
    section_breadcrumb: str,
    text: str,
) -> tuple[list[GraphEntity], list[GraphEdge]]:
    """Deterministically extract entities and typed relations from section sentences."""
    entities_by_name: dict[str, GraphEntity] = {}
    edges: list[GraphEdge] = []

    normalized_text = _MD_LINK_RE.sub(r"\1", text).replace("`", "")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", normalized_text) if s.strip()]
    for sent in sentences:
        # Strip leading sentence-starter noise word so e.g. "Because Auth-Token-Service" -> "Auth-Token-Service"
        cleaned_sent = sent
        first_word = cleaned_sent.split(" ", 1)[0] if " " in cleaned_sent else ""
        if first_word in _LEADING_NOISE_WORDS:
            cleaned_sent = cleaned_sent[len(first_word) :].lstrip()
        found = [m.group(1).strip() for m in _ENTITY_PHRASE_RE.finditer(cleaned_sent)]
        unique_found: list[str] = []
        for name in found:
            parts = name.split()
            while parts and parts[0] in _LEADING_NOISE_WORDS:
                parts.pop(0)
            name = " ".join(parts).strip()
            if len(name) < 3 or name in {"The", "This", "That", "Table", "Figure", "Section", "August", "API"}:
                continue
            if name not in unique_found:
                unique_found.append(name)
            if name not in entities_by_name:
                entities_by_name[name] = GraphEntity(
                    entity_id=f"{doc_id}:ent:{_slug(name)}",
                    name=name,
                    entity_type=_infer_entity_type(name),
                    description=sent[:220],
                    doc_id=doc_id,
                    page_number=page_number,
                    section_id=section_id,
                    section_breadcrumb=section_breadcrumb,
                )

        if len(unique_found) >= 2:
            rel_type = "RELATED_TO"
            for pattern, label in _RELATION_PATTERNS:
                if pattern.search(sent):
                    rel_type = label
                    break
            src = unique_found[0]
            for tgt in unique_found[1:3]:
                if src != tgt and src.lower() not in tgt.lower() and tgt.lower() not in src.lower():
                    edges.append(
                        GraphEdge(
                            source=src,
                            target=tgt,
                            relation=rel_type,
                            weight=1.2 if rel_type != "RELATED_TO" else 0.7,
                            evidence=sent[:260],
                            doc_id=doc_id,
                            page_number=page_number,
                            section_id=section_id,
                        )
                    )
    return list(entities_by_name.values()), edges


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _infer_entity_type(name: str) -> str:
    lower = name.lower()
    if any(k in lower for k in ("team", "squad", "group", "sre", "ops", "sec")):
        return "Team"
    if any(k in lower for k in ("policy", "soc", "iso", "gdpr", "sla", "rfc")):
        return "Policy"
    if any(k in lower for k in ("inc-", "postmortem", "outage", "incident")):
        return "Incident"
    if any(k in lower for k in ("db", "redis", "postgres", "qdrant", "cache", "cluster")):
        return "Datastore"
    return "Component"


class GraphRetrieverAdapter(BaseRetrieverAdapter):
    """
    LightRAG dual-level knowledge graph retriever (local entity + global multi-hop traversal).
    """

    strategy_name = "graph"

    def __init__(self, max_hops: int = 3) -> None:
        self.max_hops = max_hops
        self.graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self.undirected: nx.Graph = nx.Graph()
        self._doc_titles: dict[str, str] = {}
        self._entity_features: dict[str, dict[str, Any]] = {}
        self._edge_records: list[dict[str, Any]] = []
        self._idf: dict[str, float] = {}

    def index(self, documents: list[DocumentRecord]) -> None:
        self.graph = nx.MultiDiGraph()
        self.undirected = nx.Graph()
        self._doc_titles = {}
        self._entity_features = {}
        self._edge_records = []
        token_lists: list[list[str]] = []

        for doc in documents:
            self._doc_titles[doc.doc_id] = doc.title
            for ent in doc.entities:
                key = ent.name.strip()
                existing = self.graph.nodes.get(key)
                provenance = {
                    "doc_id": ent.doc_id,
                    "page_number": ent.page_number,
                    "section_id": ent.section_id,
                    "section_breadcrumb": ent.section_breadcrumb,
                }
                if existing:
                    existing["descriptions"].append(ent.description)
                    existing["provenances"].append(provenance)
                else:
                    self.graph.add_node(
                        key,
                        entity_type=ent.entity_type,
                        descriptions=[ent.description],
                        provenances=[provenance],
                    )
                self.undirected.add_node(key)

            for edge in doc.edges:
                if edge.source == edge.target:
                    continue
                for node_name in (edge.source, edge.target):
                    if node_name not in self.graph:
                        self.graph.add_node(
                            node_name,
                            entity_type=_infer_entity_type(node_name),
                            descriptions=[edge.evidence],
                            provenances=[
                                {
                                    "doc_id": edge.doc_id,
                                    "page_number": edge.page_number,
                                    "section_id": edge.section_id,
                                    "section_breadcrumb": "",
                                }
                            ],
                        )
                        self.undirected.add_node(node_name)

                self.graph.add_edge(
                    edge.source,
                    edge.target,
                    relation=edge.relation,
                    weight=edge.weight,
                    evidence=edge.evidence,
                    doc_id=edge.doc_id,
                    page_number=edge.page_number,
                    section_id=edge.section_id,
                )
                self.undirected.add_edge(edge.source, edge.target, weight=edge.weight)
                toks = tokenize(f"{edge.source} {edge.relation} {edge.target} {edge.evidence}")
                token_lists.append(toks)
                self._edge_records.append(
                    {
                        "edge": edge,
                        "tokens": toks,
                        "vec": hashed_embedding(f"{edge.source} {edge.relation} {edge.target} {edge.evidence}"),
                    }
                )

        for node_name, attrs in self.graph.nodes(data=True):
            desc = " ".join(d for d in attrs.get("descriptions", []) if d)
            toks = tokenize(f"{node_name} {attrs.get('entity_type', '')} {desc}")
            token_lists.append(toks)
            self._entity_features[node_name] = {
                "tokens": toks,
                "vec": hashed_embedding(f"{node_name} {desc}"),
                "descriptions": desc,
                "provenances": attrs.get("provenances", []),
            }

        self._idf = compute_idf(token_lists)

    def retrieve(self, query: str, top_k: int = 5, mode: str = "hybrid") -> list[EvidenceItem]:
        if self.graph.number_of_nodes() == 0:
            return []

        q_tokens = tokenize(query)
        q_vec = hashed_embedding(query)

        # 1. Seed entity matching (LightRAG local level)
        entity_scores: list[tuple[float, str]] = []
        for name, feat in self._entity_features.items():
            lex = lexical_overlap_score(q_tokens, feat["tokens"], self._idf)
            sem = max(0.0, cosine_similarity(q_vec, feat["vec"]))
            name_toks = set(tokenize(name))
            exact_bonus = 0.25 if (entity_in_query(name, query) or (name_toks and name_toks.issubset(set(q_tokens)))) else 0.0
            score = 0.62 * lex + 0.28 * sem + exact_bonus
            if score > 0.06:
                entity_scores.append((score, name))
        entity_scores.sort(key=lambda x: x[0], reverse=True)
        seed_entities = [name for _, name in entity_scores[:4]]

        # 2. Direct edge scoring (LightRAG global relation level)
        candidates: list[EvidenceItem] = []
        seen_paths: set[tuple[str, ...]] = set()

        if mode in ("hybrid", "global") and len(seed_entities) >= 2:
            # Multi-hop shortest path discovery between top matched entities
            for i in range(len(seed_entities)):
                for j in range(i + 1, len(seed_entities)):
                    src, dst = seed_entities[i], seed_entities[j]
                    try:
                        path_nodes = nx.shortest_path(self.undirected, source=src, target=dst)
                    except nx.NetworkXNoPath:
                        continue
                    if 2 <= len(path_nodes) <= self.max_hops + 1:
                        hop_item = self._build_path_evidence(path_nodes, q_tokens, q_vec, len(candidates) + 1)
                        if hop_item and tuple(hop_item.graph_path) not in seen_paths:
                            seen_paths.add(tuple(hop_item.graph_path))
                            candidates.append(hop_item)

        # 3. 1-to-2 hop neighborhood expansion around seed entities
        if mode in ("hybrid", "local"):
            for seed_score, seed in entity_scores[:3]:
                for neighbor_edge in self._incident_edges(seed):
                    u, v, data = neighbor_edge
                    path_nodes = [u, v]
                    rel = data.get("relation", "RELATED_TO")
                    graph_path = [u, f"[{rel}]", v]
                    if tuple(graph_path) in seen_paths:
                        continue
                    seen_paths.add(tuple(graph_path))
                    edge_text = f"{u} --[{rel}]--> {v}: {data.get('evidence', '')}"
                    edge_score = 0.5 * seed_score + 0.5 * lexical_overlap_score(
                        q_tokens, tokenize(edge_text), self._idf
                    )
                    # Check 2-hop extension to capture multi-hop causal/ownership chains
                    q_lower = query.lower()
                    for _, w, data2 in self._incident_edges(v):
                        if w != u and w != v:
                            rel2 = data2.get("relation", "RELATED_TO")
                            two_hop_text = f"{edge_text} | {v} --[{rel2}]--> {w}: {data2.get('evidence', '')}"
                            two_hop_lex = lexical_overlap_score(q_tokens, tokenize(two_hop_text), self._idf)
                            rel_bonus = 0.14 if (
                                (rel2 == "OWNED_BY" and any(k in q_lower for k in ("team", "own", "owner", "squad")))
                                or (rel2 in ("ENFORCED_BY", "GOVERNED_BY") and any(k in q_lower for k in ("enforce", "govern", "soc2", "policy")))
                                or (rel2 == "MITIGATED_BY" and any(k in q_lower for k in ("mitigat", "fix", "remediat")))
                            ) else 0.0
                            if two_hop_lex + rel_bonus > edge_score * 0.78:
                                two_path = [u, f"[{rel}]", v, f"[{rel2}]", w]
                                if tuple(two_path) not in seen_paths:
                                    seen_paths.add(tuple(two_path))
                                    doc_id = data2.get("doc_id") or data.get("doc_id", "")
                                    candidates.append(
                                        EvidenceItem(
                                            evidence_id=f"graph-{len(candidates) + 1}-{_slug(u)}-{_slug(w)}",
                                            strategy="graph",
                                            doc_id=doc_id,
                                            doc_title=self._doc_titles.get(doc_id, doc_id),
                                            page_number=int(data2.get("page_number") or data.get("page_number") or 1),
                                            section_id=data2.get("section_id") or data.get("section_id", ""),
                                            section_breadcrumb=self._lookup_breadcrumb(v, doc_id),
                                            graph_path=two_path,
                                            score=round(float(min(1.0, 0.45 * seed_score + 0.55 * two_hop_lex + 0.08 + rel_bonus)), 4),
                                            raw_score=round(float(two_hop_lex), 4),
                                            snippet=two_hop_text,
                                            metadata={"hops": 2, "seed_entity": seed},
                                        )
                                    )

                    doc_id = data.get("doc_id", "")
                    candidates.append(
                        EvidenceItem(
                            evidence_id=f"graph-{len(candidates) + 1}-{_slug(u)}-{_slug(v)}",
                            strategy="graph",
                            doc_id=doc_id,
                            doc_title=self._doc_titles.get(doc_id, doc_id),
                            page_number=int(data.get("page_number", 1)),
                            section_id=data.get("section_id", ""),
                            section_breadcrumb=self._lookup_breadcrumb(u, doc_id),
                            graph_path=graph_path,
                            score=round(float(min(1.0, edge_score)), 4),
                            raw_score=round(float(edge_score), 4),
                            snippet=edge_text,
                            metadata={"hops": 1, "seed_entity": seed},
                        )
                    )

        # 4. Fallback direct edge scan if sparse entity seed match
        if len(candidates) < top_k:
            for rec in self._edge_records:
                edge: GraphEdge = rec["edge"]
                gp = [edge.source, f"[{edge.relation}]", edge.target]
                if tuple(gp) in seen_paths:
                    continue
                lex = lexical_overlap_score(q_tokens, rec["tokens"], self._idf)
                sem = max(0.0, cosine_similarity(q_vec, rec["vec"]))
                score = 0.65 * lex + 0.35 * sem
                if score > 0.08:
                    seen_paths.add(tuple(gp))
                    candidates.append(
                        EvidenceItem(
                            evidence_id=f"graph-{len(candidates) + 1}-{_slug(edge.source)}",
                            strategy="graph",
                            doc_id=edge.doc_id,
                            doc_title=self._doc_titles.get(edge.doc_id, edge.doc_id),
                            page_number=edge.page_number,
                            section_id=edge.section_id,
                            section_breadcrumb=self._lookup_breadcrumb(edge.source, edge.doc_id),
                            graph_path=gp,
                            score=round(float(score), 4),
                            raw_score=round(float(score), 4),
                            snippet=f"{edge.source} --[{edge.relation}]--> {edge.target}: {edge.evidence}",
                            metadata={"hops": 1},
                        )
                    )

        candidates.sort(key=lambda item: item.score, reverse=True)
        return candidates[:top_k]

    def _incident_edges(self, node: str) -> list[tuple[str, str, dict[str, Any]]]:
        edges: list[tuple[str, str, dict[str, Any]]] = []
        for _, v, data in self.graph.out_edges(node, data=True):
            edges.append((node, v, data))
        for u, _, data in self.graph.in_edges(node, data=True):
            edges.append((u, node, data))
        return edges

    def _lookup_breadcrumb(self, entity_name: str, doc_id: str) -> str:
        feat = self._entity_features.get(entity_name)
        if not feat:
            return ""
        for prov in feat["provenances"]:
            if prov.get("doc_id") == doc_id and prov.get("section_breadcrumb"):
                return prov["section_breadcrumb"]
        for prov in feat["provenances"]:
            if prov.get("section_breadcrumb"):
                return prov["section_breadcrumb"]
        return ""

    def _build_path_evidence(
        self, path_nodes: list[str], q_tokens: list[str], q_vec, idx: int
    ) -> EvidenceItem | None:
        formatted_path: list[str] = [path_nodes[0]]
        evidences: list[str] = []
        primary_doc = ""
        primary_page = 1
        primary_sec = ""
        docs_touched: set[str] = set()

        for a, b in zip(path_nodes, path_nodes[1:], strict=False):
            edge_data = self._best_edge_between(a, b)
            if not edge_data:
                return None
            rel = edge_data.get("relation", "RELATED_TO")
            formatted_path.extend([f"[{rel}]", b])
            evidences.append(f"{a} --[{rel}]--> {b}: {edge_data.get('evidence', '')}")
            doc_id = edge_data.get("doc_id", "")
            if doc_id:
                docs_touched.add(doc_id)
                if not primary_doc:
                    primary_doc = doc_id
                    primary_page = int(edge_data.get("page_number", 1))
                    primary_sec = edge_data.get("section_id", "")

        combined_text = " | ".join(evidences)
        lex = lexical_overlap_score(q_tokens, tokenize(combined_text), self._idf)
        sem = max(0.0, cosine_similarity(q_vec, hashed_embedding(combined_text)))
        # Multi-hop cross-document bonus mirrors LightRAG global bridging strength
        bridge_bonus = 0.14 if len(docs_touched) > 1 else 0.08
        score = min(1.0, 0.58 * lex + 0.28 * sem + bridge_bonus)
        return EvidenceItem(
            evidence_id=f"graph-path-{idx}-{_slug(path_nodes[0])}-{_slug(path_nodes[-1])}",
            strategy="graph",
            doc_id=primary_doc,
            doc_title=self._doc_titles.get(primary_doc, primary_doc),
            page_number=primary_page,
            section_id=primary_sec,
            section_breadcrumb=self._lookup_breadcrumb(path_nodes[0], primary_doc),
            graph_path=formatted_path,
            score=round(float(score), 4),
            raw_score=round(float(lex), 4),
            snippet=combined_text,
            metadata={"hops": len(path_nodes) - 1, "docs_touched": sorted(docs_touched)},
        )

    def _best_edge_between(self, a: str, b: str) -> dict[str, Any] | None:
        if self.graph.has_edge(a, b):
            data_map = self.graph.get_edge_data(a, b)
            return next(iter(data_map.values()))
        if self.graph.has_edge(b, a):
            data_map = self.graph.get_edge_data(b, a)
            return next(iter(data_map.values()))
        return None
