"""Root URL configuration routing Django Admin and the retrieval_web application."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("retrieval_web.urls")),
]
