"""Application Security Module: Rate Limiting, Security Headers (CSP/HSTS/Frame), and Admin Token Guard."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Header, HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from src.config import ADMIN_ACCESS_TOKEN, RATE_LIMIT_AI_PER_MIN, RATE_LIMIT_PER_MIN


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach OWASP-recommended HTTP security headers to every response."""

    CSP_POLICY = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: https:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    async def dispatch(self, request: Request, call_next) -> Response:
        # Reject oversized payloads (> 64 KB) to prevent memory DoS
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > 65536:
            return JSONResponse(status_code=413, content={"detail": "請求內容過大 (上限 64KB)。"})

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Content-Security-Policy"] = self.CSP_POLICY
        # Prevent stale browser/iOS Safari caching of HTML/JS/CSS after deploys
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP sliding-window rate limiter protecting API endpoints & AI quota from abuse."""

    SENSITIVE_PREFIXES = (
        "/api/ai-analyze",
        "/api/ai/config",
        "/api/vault/distill",
        "/api/vault/record",
        "/api/scheduler/trigger",
        "/api/daily/sync-grade",
    )

    def __init__(self, app) -> None:
        super().__init__(app)
        self._general_hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._sensitive_hits: Dict[str, Deque[float]] = defaultdict(deque)

    @staticmethod
    def _client_ip(request: Request) -> str:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    @staticmethod
    def _check_bucket(bucket: Deque[float], now: float, limit: int, window_sec: float = 60.0) -> bool:
        cutoff = now - window_sec
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)

        ip = self._client_ip(request)
        now = time.monotonic()

        if not self._check_bucket(self._general_hits[ip], now, RATE_LIMIT_PER_MIN):
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "60"},
                content={"detail": "請求過於頻繁，請於 1 分鐘後再試 (Rate Limit)。"},
            )

        if any(path.startswith(p) for p in self.SENSITIVE_PREFIXES):
            if not self._check_bucket(self._sensitive_hits[ip], now, RATE_LIMIT_AI_PER_MIN):
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": "60"},
                    content={"detail": "AI / 同步操作過於頻繁，請稍候再試 (Anti-Abuse Protection)。"},
                )

        return await call_next(request)


def verify_admin_token(x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")) -> None:
    """
    Protect sensitive write/admin endpoints when ADMIN_ACCESS_TOKEN is configured in environment.
    Uses constant-time comparison to prevent timing attacks.
    """
    if not ADMIN_ACCESS_TOKEN:
        return
    if not x_admin_token or not hmac.compare_digest(x_admin_token.strip(), ADMIN_ACCESS_TOKEN):
        raise HTTPException(
            status_code=401,
            detail="管理員存取驗證失敗：請先於右上角「⚡ AI API 設定」輸入正確的管理員密碼 (ADMIN_ACCESS_TOKEN)。",
        )
