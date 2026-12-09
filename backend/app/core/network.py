"""Trusted-proxy-aware client IP extraction utilities."""

from fastapi import Request

from app.core.config import get_settings


def get_trusted_client_ip(request: Request) -> str:
    """
    Return the client IP address safely.

    Only trust X-Real-IP / X-Forwarded-For headers when the immediate TCP peer
    is explicitly listed in TRUSTED_PROXIES (for example, local Nginx on 127.0.0.1).
    """
    settings = get_settings()
    direct_ip = request.client.host if request.client and request.client.host else "unknown"

    if direct_ip not in settings.trusted_proxies_set:
        return direct_ip

    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip

    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        # Walk from right to left and take the right-most non-trusted proxy IP.
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        for candidate in reversed(parts):
            if candidate not in settings.trusted_proxies_set:
                return candidate
        if parts:
            return parts[0]

    return direct_ip
