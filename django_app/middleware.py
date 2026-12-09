"""Observability middleware attaching X-Request-ID and X-Response-Time-Ms headers."""

from __future__ import annotations

import time
import uuid

from django.http import HttpRequest, HttpResponse


class RequestObservabilityMiddleware:
    """Propagate or generate `X-Request-ID` and record wall-clock response timing."""

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        req_id = request.META.get("HTTP_X_REQUEST_ID", "").strip() or uuid.uuid4().hex[:16]
        request.request_id = req_id  # type: ignore[attr-defined]
        t0 = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        response["X-Request-ID"] = req_id
        response["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
        return response
