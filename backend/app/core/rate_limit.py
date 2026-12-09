"""In-memory sliding-window IP rate limiter and admin login failure cooldown."""

import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.network import get_trusted_client_ip


class SlidingWindowRateLimiter:
    """Thread-safe per-(scope, client_ip) sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._events: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    def check(self, scope: str, client_ip: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (scope, client_ip)
        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait before trying again.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


class AdminLoginCooldownTracker:
    """Temporary cooldown tracker for repeated failed admin login attempts."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._failures: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._blocked_until: Dict[Tuple[str, str], float] = {}

    def ensure_not_locked(self, username: str, client_ip: str) -> None:
        now = time.monotonic()
        key = (username.lower(), client_ip)
        with self._lock:
            until = self._blocked_until.get(key)
            if until and until > now:
                retry_after = max(1, int(until - now) + 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Too many failed admin login attempts. "
                        f"Please try again in {retry_after} second(s)."
                    ),
                    headers={"Retry-After": str(retry_after)},
                )
            if until and until <= now:
                del self._blocked_until[key]

    def record_failure(self, username: str, client_ip: str) -> None:
        settings = get_settings()
        now = time.monotonic()
        window = settings.ADMIN_LOGIN_COOLDOWN_SECONDS
        max_failures = settings.ADMIN_LOGIN_MAX_FAILURES
        cutoff = now - window
        key = (username.lower(), client_ip)
        with self._lock:
            bucket = self._failures[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(now)
            if len(bucket) >= max_failures:
                self._blocked_until[key] = now + window
                self._failures.pop(key, None)

    def clear_failures(self, username: str, client_ip: str) -> None:
        key = (username.lower(), client_ip)
        with self._lock:
            self._failures.pop(key, None)
            self._blocked_until.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._blocked_until.clear()


rate_limiter = SlidingWindowRateLimiter()
admin_cooldown = AdminLoginCooldownTracker()


def rate_limit_dependency(scope: str, limit_attr: str):
    """Build a FastAPI dependency enforcing IP rate limits for a route."""

    def _enforce(request: Request) -> None:
        settings = get_settings()
        if not settings.RATE_LIMIT_ENABLED:
            return
        limit = getattr(settings, limit_attr)
        client_ip = get_trusted_client_ip(request)
        rate_limiter.check(
            scope=scope,
            client_ip=client_ip,
            limit=limit,
            window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
        )

    return _enforce
