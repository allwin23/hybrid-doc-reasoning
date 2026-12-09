"""URL routing for Django UI pages and REST JSON endpoints."""

from django.urls import path

from retrieval_web import views

app_name = "retrieval_web"

urlpatterns = [
    path("", views.workbench, name="workbench"),
    path("corpus/", views.corpus_explorer, name="corpus"),
    path("corpus/<str:doc_id>/", views.document_detail, name="document_detail"),
    path("graph/", views.graph_explorer, name="graph_explorer"),
    path("visuals/", views.visual_gallery, name="visual_gallery"),
    path("jobs/", views.jobs_monitor, name="jobs"),
    path("traces/<int:trace_id>/", views.trace_detail, name="trace_detail"),
    path("pages/<str:filename>", views.serve_page_image, name="page_image"),
    path("health", views.health_api, name="health"),
    path("health/live", views.health_live, name="health_live"),
    path("health/ready", views.health_ready, name="health_ready"),
    path("api/health", views.health_api, name="api_health"),
    path("api/schema", views.schema_api, name="api_schema"),
    path("api/documents", views.documents_api, name="api_documents"),
    path("api/documents/<str:doc_id>", views.document_detail_api, name="api_document_detail"),
    path("api/documents/<str:doc_id>/tree", views.document_tree_api, name="api_document_tree"),
    path("api/documents/<str:doc_id>/reindex", views.document_reindex_api, name="api_document_reindex"),
    path("api/ingest", views.ingest_api, name="api_ingest"),
    path("api/ingest/upload", views.ingest_upload_api, name="api_ingest_upload"),
    path("api/jobs", views.jobs_api, name="api_jobs"),
    path("api/jobs/<str:job_id>", views.job_detail_api, name="api_job_detail"),
    path("api/query", views.query_api, name="api_query"),
    path("api/query/stream", views.query_stream_api, name="api_query_stream"),
    path("api/query/batch", views.query_batch_api, name="api_query_batch"),
    path("api/history", views.history_api, name="api_history"),
    path("api/history/export.csv", views.history_export_csv, name="api_history_export_csv"),
    path("api/traces/<int:trace_id>", views.trace_detail_api, name="api_trace_detail"),
    path("api/traces/<int:trace_id>/feedback", views.trace_feedback_api, name="api_trace_feedback"),
    path("api/metrics", views.metrics_api, name="api_metrics"),
    path("api/graph/subgraph", views.graph_subgraph_api, name="api_graph_subgraph"),
    path("api/graph/mermaid", views.graph_mermaid_api, name="api_graph_mermaid"),
    path("api/graph/entities", views.graph_entities_api, name="api_graph_entities"),
    path("api/collections", views.collections_api, name="api_collections"),
    path("api/collections/<str:collection>/clear", views.collection_clear_api, name="api_collection_clear"),
    path("api/eval/summary", views.eval_summary_api, name="api_eval_summary"),
    path("api/eval/export.md", views.eval_export_markdown, name="api_eval_export_md"),
]
