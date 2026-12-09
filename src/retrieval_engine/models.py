"""Pydantic domain models for documents, indexes, retrieval evidence, and citations."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

StrategyName = Literal["auto", "tree", "graph", "hippo", "visual", "hybrid", "baseline"]
RegionType = Literal["table", "chart", "multi_column", "figure", "text_block"]


class VisualRegion(BaseModel):
    """A layout-aware visual element on a document page (table, chart, or column block)."""

    region_id: str
    doc_id: str
    page_number: int
    region_type: RegionType
    title: str
    bbox: list[float] = Field(default_factory=lambda: [0.05, 0.1, 0.95, 0.45])
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    series: dict[str, dict[str, Any]] = Field(default_factory=dict)
    raw_text: str = ""
    image_path: str | None = None


class PageContent(BaseModel):
    """Canonical per-page representation linking text, sections, and rendered image."""

    page_number: int
    raw_text: str
    layout_mode: Literal["single_column", "multi_column", "mixed_visual"] = "single_column"
    image_path: str | None = None
    section_ids: list[str] = Field(default_factory=list)


class TreeNode(BaseModel):
    """PageIndex-style hierarchical section node preserving document outline without flat chunking."""

    node_id: str
    doc_id: str
    title: str
    level: int
    breadcrumb: str
    page_start: int
    page_end: int
    summary: str = ""
    text: str = ""
    token_count: int = 0
    children: list[TreeNode] = Field(default_factory=list)


class GraphEntity(BaseModel):
    """LightRAG-style knowledge graph entity with document/section provenance."""

    entity_id: str
    name: str
    entity_type: str
    description: str = ""
    doc_id: str
    page_number: int
    section_id: str
    section_breadcrumb: str = ""


class GraphEdge(BaseModel):
    """Directed typed relationship connecting two entities with verifiable provenance."""

    source: str
    target: str
    relation: str
    weight: float = 1.0
    evidence: str = ""
    doc_id: str
    page_number: int
    section_id: str


class DocumentRecord(BaseModel):
    """Complete ingested representation of a multi-page document across all three index views."""

    doc_id: str
    title: str
    source_path: str
    doc_type: str
    collection: str = "default"
    content_sha256: str = ""
    page_count: int
    pages: list[PageContent] = Field(default_factory=list)
    tree: list[TreeNode] = Field(default_factory=list)
    visual_regions: list[VisualRegion] = Field(default_factory=list)
    entities: list[GraphEntity] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    """Normalized retrieval hit returned by an adapter prior to or after fusion."""

    evidence_id: str
    strategy: Literal["tree", "graph", "hippo", "visual", "baseline"]
    doc_id: str
    doc_title: str = ""
    page_number: int
    section_id: str = ""
    section_breadcrumb: str = ""
    visual_region_id: str | None = None
    bbox: list[float] | None = None
    image_url: str | None = None
    graph_path: list[str] = Field(default_factory=list)
    score: float
    raw_score: float = 0.0
    snippet: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class Citation(BaseModel):
    """Verifiable source citation attached to the synthesized answer."""

    citation_id: str
    doc_id: str
    doc_title: str
    page_number: int
    section_breadcrumb: str = ""
    visual_region_id: str | None = None
    bbox: list[float] | None = None
    graph_path: list[str] = Field(default_factory=list)
    image_url: str | None = None
    excerpt: str
    strategy: str


class RoutingDecision(BaseModel):
    """Query router decision detailing intent classification and adapter weights."""

    query_intent: Literal["structural", "multi_hop", "associative_ppr", "visual_layout", "hybrid", "baseline"]
    weights: dict[str, float]
    active_strategies: list[str]
    reasons: list[str] = Field(default_factory=list)


class LatencyBreakdown(BaseModel):
    """Stage-by-stage timing breakdown in milliseconds."""

    routing_ms: float = 0.0
    tree_ms: float = 0.0
    graph_ms: float = 0.0
    hippo_ms: float = 0.0
    visual_ms: float = 0.0
    baseline_ms: float = 0.0
    fusion_ms: float = 0.0
    synthesis_ms: float = 0.0
    total_ms: float = 0.0


class CitationVerificationItem(BaseModel):
    """Per-citation verification diagnostics."""

    citation_id: str
    doc_id: str
    page_number: int
    verified: bool
    page_in_bounds: bool
    excerpt_overlap: float
    region_valid: bool
    graph_path_valid: bool = True
    reason: str


class VerificationSummary(BaseModel):
    """Aggregate grounding verification report for a QueryResponse."""

    total_citations: int
    verified_citations: int
    dangling_markers: list[str] = Field(default_factory=list)
    grounding_score: float = 0.0
    items: list[CitationVerificationItem] = Field(default_factory=list)


class QueryResponse(BaseModel):
    """Full structured output for `/query` and CLI evaluation."""

    query: str
    strategy_requested: StrategyName
    routing: RoutingDecision
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    tree_paths: list[str] = Field(default_factory=list)
    graph_paths: list[list[str]] = Field(default_factory=list)
    hippo_paths: list[list[str]] = Field(default_factory=list)
    visual_hits: list[dict[str, Any]] = Field(default_factory=list)
    verification: VerificationSummary | None = None
    abstained: bool = False
    cache_hit: bool = False
    latency: LatencyBreakdown
    estimated_tokens: int = 0
