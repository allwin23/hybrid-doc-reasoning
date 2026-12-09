"""Django ORM models persisting documents, trees, KG entities/edges, visual regions, queries, and eval runs."""

from __future__ import annotations

import hashlib
import secrets

from django.db import models


class IndexedDocument(models.Model):
    doc_id = models.CharField(max_length=160, unique=True, db_index=True)
    title = models.CharField(max_length=300)
    source_path = models.TextField()
    doc_type = models.CharField(max_length=40)
    collection = models.CharField(max_length=100, default="default", db_index=True)
    content_sha256 = models.CharField(max_length=64, blank=True, default="")
    page_count = models.PositiveIntegerField(default=0)
    tree_node_count = models.PositiveIntegerField(default=0)
    visual_region_count = models.PositiveIntegerField(default=0)
    entity_count = models.PositiveIntegerField(default=0)
    edge_count = models.PositiveIntegerField(default=0)
    ingested_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["doc_id"]

    def __str__(self) -> str:
        return f"{self.doc_id} ({self.page_count}p)"


class DocumentPage(models.Model):
    document = models.ForeignKey(IndexedDocument, on_delete=models.CASCADE, related_name="pages")
    page_number = models.PositiveIntegerField()
    layout_mode = models.CharField(max_length=32, default="single_column")
    raw_text = models.TextField(blank=True)
    image_filename = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["document", "page_number"]
        unique_together = [("document", "page_number")]

    def __str__(self) -> str:
        return f"{self.document.doc_id} p.{self.page_number}"


class SectionTreeNode(models.Model):
    document = models.ForeignKey(IndexedDocument, on_delete=models.CASCADE, related_name="tree_nodes")
    node_id = models.CharField(max_length=200, db_index=True)
    title = models.CharField(max_length=300)
    level = models.PositiveSmallIntegerField(default=1)
    breadcrumb = models.TextField()
    page_start = models.PositiveIntegerField(default=1)
    page_end = models.PositiveIntegerField(default=1)
    summary = models.TextField(blank=True)
    token_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["document", "node_id"]
        unique_together = [("document", "node_id")]

    def __str__(self) -> str:
        return f"{self.document.doc_id}: {self.breadcrumb}"


class KnowledgeEntity(models.Model):
    document = models.ForeignKey(IndexedDocument, on_delete=models.CASCADE, related_name="entities")
    entity_id = models.CharField(max_length=240, db_index=True)
    name = models.CharField(max_length=240, db_index=True)
    entity_type = models.CharField(max_length=64, default="Component")
    description = models.TextField(blank=True)
    page_number = models.PositiveIntegerField(default=1)
    section_breadcrumb = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.entity_type})"


class KnowledgeEdge(models.Model):
    document = models.ForeignKey(IndexedDocument, on_delete=models.CASCADE, related_name="edges")
    source = models.CharField(max_length=240, db_index=True)
    target = models.CharField(max_length=240, db_index=True)
    relation = models.CharField(max_length=80, db_index=True)
    weight = models.FloatField(default=1.0)
    evidence = models.TextField(blank=True)
    page_number = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-weight", "source"]

    def __str__(self) -> str:
        return f"{self.source} -[{self.relation}]-> {self.target}"


class VisualRegionRecord(models.Model):
    document = models.ForeignKey(IndexedDocument, on_delete=models.CASCADE, related_name="visual_regions")
    region_id = models.CharField(max_length=200, unique=True, db_index=True)
    page_number = models.PositiveIntegerField(default=1)
    region_type = models.CharField(max_length=32)
    title = models.CharField(max_length=300)
    bbox_json = models.JSONField(default=list)
    headers_json = models.JSONField(default=list)
    rows_json = models.JSONField(default=list)
    series_json = models.JSONField(default=dict)

    class Meta:
        ordering = ["document", "page_number", "region_id"]

    def __str__(self) -> str:
        return f"{self.region_id} ({self.region_type})"


class QueryRunLog(models.Model):
    query_text = models.TextField()
    collection = models.CharField(max_length=100, default="default", db_index=True)
    strategy_requested = models.CharField(max_length=32, default="auto")
    query_intent = models.CharField(max_length=32, default="hybrid")
    weights_json = models.JSONField(default=dict)
    answer_text = models.TextField()
    citations_json = models.JSONField(default=list)
    verification_json = models.JSONField(default=dict)
    grounding_score = models.FloatField(default=1.0)
    abstained = models.BooleanField(default=False)
    tree_paths_json = models.JSONField(default=list)
    graph_paths_json = models.JSONField(default=list)
    hippo_paths_json = models.JSONField(default=list)
    visual_hits_json = models.JSONField(default=list)
    latency_json = models.JSONField(default=dict)
    total_ms = models.FloatField(default=0.0)
    estimated_tokens = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.query_intent}] {self.query_text[:60]}"


class IngestionJob(models.Model):
    job_id = models.CharField(max_length=64, unique=True, db_index=True)
    collection = models.CharField(max_length=100, default="default")
    source_description = models.TextField()
    status = models.CharField(max_length=24, default="pending", db_index=True)
    document_count = models.PositiveIntegerField(default=0)
    duration_ms = models.FloatField(default=0.0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Job {self.job_id} ({self.status})"


class WorkspaceAPIKey(models.Model):
    name = models.CharField(max_length=120)
    key_prefix = models.CharField(max_length=16, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True, db_index=True)
    collection_scope = models.CharField(max_length=100, blank=True, default="")
    rate_limit_rpm = models.PositiveIntegerField(default=120)
    is_active = models.BooleanField(default=True, db_index=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        status = "active" if self.is_active else "revoked"
        return f"{self.name} ({self.key_prefix}..., {status})"

    @staticmethod
    def hash_raw_key(raw_key: str) -> str:
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @classmethod
    def issue_key(
        cls,
        name: str,
        collection_scope: str = "",
        rate_limit_rpm: int = 120,
    ) -> tuple[WorkspaceAPIKey, str]:
        raw_key = f"hdr_{secrets.token_urlsafe(24)}"
        obj = cls.objects.create(
            name=name,
            key_prefix=raw_key[:12],
            key_hash=cls.hash_raw_key(raw_key),
            collection_scope=collection_scope,
            rate_limit_rpm=rate_limit_rpm,
        )
        return obj, raw_key


class QueryFeedback(models.Model):
    RATING_CHOICES = [(1, "Helpful"), (-1, "Needs Improvement")]

    trace = models.ForeignKey(QueryRunLog, on_delete=models.CASCADE, related_name="feedbacks")
    rating = models.SmallIntegerField(choices=RATING_CHOICES)
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Trace #{self.trace_id}: {self.rating:+d}"


class BenchmarkRun(models.Model):
    top_k = models.PositiveSmallIntegerField(default=5)
    query_count = models.PositiveIntegerField(default=0)
    baseline_hit_at_k = models.FloatField(default=0.0)
    hybrid_hit_at_k = models.FloatField(default=0.0)
    baseline_citation_acc = models.FloatField(default=0.0)
    hybrid_citation_acc = models.FloatField(default=0.0)
    baseline_p50_ms = models.FloatField(default=0.0)
    hybrid_p50_ms = models.FloatField(default=0.0)
    summary_json = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Benchmark top_k={self.top_k} hybrid_cit={self.hybrid_citation_acc:.3f}"
