"""API key authentication, collection scope checks, and sliding-window rate limiting."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from django.http import HttpRequest, JsonResponse
from django.utils import timezone

from retrieval_web.models import WorkspaceAPIKey


class SlidingWindowRateLimiter:
    """Thread-safe 60-second sliding-window rate limiter keyed by API key or client IP."""

    def __init__(self, window_sec: float = 60.0) -> None:
        self.window_sec = window_sec
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, subject: str, limit_rpm: int) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)`."""
        if limit_rpm <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_sec
        with self._lock:
            q = self._hits[subject]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit_rpm:
                retry_after = max(1, int(self.window_sec - (now - q[0])) + 1)
                return False, retry_after
            q.append(now)
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


RATE_LIMITER = SlidingWindowRateLimiter()


def extract_api_key(request: HttpRequest) -> str | None:
    """Read Bearer token from Authorization header or X-API-Key header."""
    auth_header = request.META.get("HTTP_AUTHORIZATION", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    x_key = request.META.get("HTTP_X_API_KEY", "").strip()
    return x_key or None


def authorize_api_request(
    request: HttpRequest,
    requested_collection: str | None = None,
) -> tuple[WorkspaceAPIKey | None, JsonResponse | None]:
    """
    Validate API key (when REQUIRE_API_KEY is enabled) and enforce collection scope + rate limits.

    Returns `(api_key_obj, error_response)`. If `error_response` is not None, return it immediately.
    """
    require_key = os.getenv("REQUIRE_API_KEY", "false").lower() in ("1", "true", "yes")
    default_rpm = int(os.getenv("RATE_LIMIT_RPM", "120"))
    raw_key = extract_api_key(request)

    key_obj: WorkspaceAPIKey | None = None
    if raw_key:
        key_hash = WorkspaceAPIKey.hash_raw_key(raw_key)
        key_obj = WorkspaceAPIKey.objects.filter(key_hash=key_hash, is_active=True).first()
        if key_obj is None:
            return None, JsonResponse({"error": "Invalid or revoked API key."}, status=401)
        WorkspaceAPIKey.objects.filter(id=key_obj.id).update(last_used_at=timezone.now())
    elif require_key:
        return None, JsonResponse({"error": "Authentication required (`X-API-Key` or `Authorization: Bearer`)."}, status=401)

    if key_obj and key_obj.collection_scope and requested_collection:
        if requested_collection != key_obj.collection_scope:
            return None, JsonResponse(
                {"error": f"API key scoped to collection `{key_obj.collection_scope}`, denied `{requested_collection}`."},
                status=403,
            )

    subject = f"key:{key_obj.key_prefix}" if key_obj else f"ip:{request.META.get('REMOTE_ADDR', 'local')}"
    rpm = key_obj.rate_limit_rpm if key_obj else default_rpm
    allowed, retry_after = RATE_LIMITER.check_and_record(subject, rpm)
    if not allowed:
        resp = JsonResponse({"error": "Rate limit exceeded.", "retry_after": retry_after}, status=429)
        resp["Retry-After"] = str(retry_after)
        return None, resp

    return key_obj, None
