"""Tests for RequestObservabilityMiddleware headers."""

from __future__ import annotations

import pytest


@pytest.mark.django_db
def test_observability_middleware_sets_request_id_and_timing_headers(client) -> None:
    resp = client.get("/health/live")
    assert resp.status_code == 200
    assert "X-Request-ID" in resp
    assert len(resp["X-Request-ID"]) >= 8
    assert float(resp["X-Response-Time-Ms"]) >= 0.0

    # Custom X-Request-ID header should be echoed back
    custom = client.get("/health/live", HTTP_X_REQUEST_ID="trace-abc-999")
    assert custom["X-Request-ID"] == "trace-abc-999"
