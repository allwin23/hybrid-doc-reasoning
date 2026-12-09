"""URL routing for Django UI pages and REST JSON endpoints."""

from django.urls import path

from retrieval_web import views

app_name = "retrieval_web"

urlpatterns = [
    path("", views.workbench, name="workbench"),
    path("corpus/", views.corpus_explorer, name="corpus"),
    path("corpus/<str:doc_id>/", views.document_detail, name="document_detail"),
    path("pages/<str:filename>", views.serve_page_image, name="page_image"),
    path("health", views.health_api, name="health"),
    path("api/health", views.health_api, name="api_health"),
    path("api/documents", views.documents_api, name="api_documents"),
    path("api/documents/<str:doc_id>", views.document_detail_api, name="api_document_detail"),
    path("api/ingest", views.ingest_api, name="api_ingest"),
    path("api/ingest/upload", views.ingest_upload_api, name="api_ingest_upload"),
    path("api/query", views.query_api, name="api_query"),
    path("api/history", views.history_api, name="api_history"),
    path("api/eval/summary", views.eval_summary_api, name="api_eval_summary"),
]
