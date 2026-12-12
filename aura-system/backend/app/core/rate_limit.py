"""
Sliding-window rate limiting as FastAPI dependencies. No external service needed.

Before sign-in requests are counted per client IP; after sign-in per user (so one noisy user cannot
use up a whole organization's allowance, and a shared office IP does not block everyone).
A refused request gets HTTP 429 with a Retry-After header. Limits are read from settings on every
request, so they can be changed without code changes.

Limitation: counters live in this process. With several backend workers each keeps its own count,
so the effective limit is limit x workers. Move the counters to Redis if that matters.
"""

import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, Optional

from fastapi import Depends, HTTPException, Request, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import settings

_MAX_TRACKED_KEYS = 50_000


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float, now: Optional[float] = None) -> float:
        """Records a hit. Returns 0 if allowed, otherwise the seconds until a slot frees up."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return max(window_seconds - (now - hits[0]), 0.001)
            hits.append(now)
            if len(self._hits) > _MAX_TRACKED_KEYS:
                self._evict(now, window_seconds)
            return 0.0

    def _evict(self, now: float, window_seconds: float) -> None:
        for k in [k for k, h in self._hits.items() if not h or now - h[-1] >= window_seconds]:
            del self._hits[k]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _refuse(retry_after: float) -> None:
    seconds = max(int(retry_after + 0.999), 1)
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many requests. Please try again in {seconds} seconds.",
        headers={"Retry-After": str(seconds)},
    )


def limit_by_ip(name: str, limit_setting: str, window_seconds: float) -> Callable:
    """Dependency for routes used before sign-in."""
    def dependency(request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        wait = limiter.check(f"{name}:ip:{client_ip(request)}", getattr(settings, limit_setting), window_seconds)
        if wait:
            _refuse(wait)
    return dependency


def limit_by_user(name: str, limit_setting: str, window_seconds: float) -> Callable:
    """Dependency for signed-in routes (an invalid token is rejected with 401 before anything is counted)."""
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        wait = limiter.check(f"{name}:user:{user.org_id}:{user.user_id}", getattr(settings, limit_setting), window_seconds)
        if wait:
            _refuse(wait)
    return dependency


login_limit = limit_by_ip("login", "RATE_LIMIT_LOGIN_PER_MINUTE", 60)
register_limit = limit_by_ip("register", "RATE_LIMIT_REGISTER_PER_HOUR", 3600)
verify_limit = limit_by_user("verify", "RATE_LIMIT_VERIFY_PER_MINUTE", 60)
upload_limit = limit_by_user("upload", "RATE_LIMIT_UPLOAD_PER_MINUTE", 60)
admin_limit = limit_by_user("admin", "RATE_LIMIT_ADMIN_PER_HOUR", 3600)
