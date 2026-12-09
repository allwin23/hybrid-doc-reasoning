"""Django Admin configuration for inspecting ingested corpora, KG, visual regions, and query traces."""

from django.contrib import admin

from retrieval_web.models import (
    BenchmarkRun,
    DocumentPage,
    IndexedDocument,
    IngestionJob,
    KnowledgeEdge,
    KnowledgeEntity,
    QueryFeedback,
    QueryRunLog,
    SectionTreeNode,
    VisualRegionRecord,
    WorkspaceAPIKey,
)


@admin.register(IndexedDocument)
class IndexedDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "doc_id",
        "collection",
        "title",
        "doc_type",
        "page_count",
        "tree_node_count",
        "visual_region_count",
        "entity_count",
        "edge_count",
        "updated_at",
    )
    search_fields = ("doc_id", "title", "collection")
    list_filter = ("doc_type", "collection")


@admin.register(DocumentPage)
class DocumentPageAdmin(admin.ModelAdmin):
    list_display = ("document", "page_number", "layout_mode", "image_filename")
    list_filter = ("layout_mode",)
    search_fields = ("document__doc_id", "raw_text")


@admin.register(SectionTreeNode)
class SectionTreeNodeAdmin(admin.ModelAdmin):
    list_display = ("document", "node_id", "level", "title", "page_start", "page_end", "token_count")
    list_filter = ("level",)
    search_fields = ("title", "breadcrumb", "summary")


@admin.register(KnowledgeEntity)
class KnowledgeEntityAdmin(admin.ModelAdmin):
    list_display = ("name", "entity_type", "document", "page_number")
    list_filter = ("entity_type",)
    search_fields = ("name", "description")


@admin.register(KnowledgeEdge)
class KnowledgeEdgeAdmin(admin.ModelAdmin):
    list_display = ("source", "relation", "target", "weight", "document", "page_number")
    list_filter = ("relation",)
    search_fields = ("source", "target", "evidence")


@admin.register(VisualRegionRecord)
class VisualRegionRecordAdmin(admin.ModelAdmin):
    list_display = ("region_id", "document", "page_number", "region_type", "title")
    list_filter = ("region_type",)
    search_fields = ("region_id", "title")


@admin.register(QueryRunLog)
class QueryRunLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "collection",
        "strategy_requested",
        "query_intent",
        "grounding_score",
        "abstained",
        "total_ms",
        "short_query",
    )
    list_filter = ("collection", "strategy_requested", "query_intent", "abstained")
    search_fields = ("query_text", "answer_text")

    @admin.display(description="Query")
    def short_query(self, obj: QueryRunLog) -> str:
        return obj.query_text[:80]


@admin.register(IngestionJob)
class IngestionJobAdmin(admin.ModelAdmin):
    list_display = ("job_id", "collection", "status", "document_count", "duration_ms", "created_at", "finished_at")
    list_filter = ("status", "collection")
    search_fields = ("job_id", "source_description", "error_message")


@admin.register(WorkspaceAPIKey)
class WorkspaceAPIKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "key_prefix", "collection_scope", "rate_limit_rpm", "is_active", "last_used_at")
    list_filter = ("is_active", "collection_scope")
    search_fields = ("name", "key_prefix")


@admin.register(QueryFeedback)
class QueryFeedbackAdmin(admin.ModelAdmin):
    list_display = ("trace", "rating", "comment", "created_at")
    list_filter = ("rating",)
    search_fields = ("comment",)


@admin.register(BenchmarkRun)
class BenchmarkRunAdmin(admin.ModelAdmin):
    list_display = ("created_at", "top_k", "query_count", "baseline_citation_acc", "hybrid_citation_acc", "hybrid_p50_ms")
