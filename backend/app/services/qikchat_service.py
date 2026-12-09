"""QikChat WhatsApp API delivery service (credentials and endpoint driven strictly via .env)."""

import logging
from typing import Any, Dict, Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class QikChatConfigError(Exception):
    """Raised when QikChat endpoint or API key is not configured."""


class QikChatDeliveryError(Exception):
    """Raised when QikChat returns an error or cannot be reached."""


class OtpSender(Protocol):
    """Protocol for OTP delivery so tests can substitute a mock sender safely."""

    def send_otp(self, whatsapp_number: str, otp: str, recipient_name: str) -> None:
        ...


class QikChatClient:
    """HTTP client for sending WhatsApp OTP messages through QikChat."""

    def send_otp(self, whatsapp_number: str, otp: str, recipient_name: str) -> None:
        settings = get_settings()
        if not settings.QIKCHAT_API_URL or not settings.QIKCHAT_API_KEY:
            raise QikChatConfigError(
                "QikChat WhatsApp API is not configured yet. "
                "Set QIKCHAT_API_URL and QIKCHAT_API_KEY in backend/.env using the Computer Centre documentation."
            )

        if (
            settings.APP_ENV.lower() == "production"
            and not settings.QIKCHAT_API_URL.strip().lower().startswith("https://")
        ):
            raise QikChatConfigError(
                "QIKCHAT_API_URL must use HTTPS in production."
            )

        auth_value = (
            f"{settings.QIKCHAT_AUTH_PREFIX} {settings.QIKCHAT_API_KEY}".strip()
            if settings.QIKCHAT_AUTH_PREFIX
            else settings.QIKCHAT_API_KEY
        )
        headers = {
            settings.QIKCHAT_AUTH_HEADER: auth_value,
            "Content-Type": "application/json",
        }

        # Standard Indian E.164/numeric format; exact QikChat payload fields should match
        # the Computer Centre's official QikChat API schema once supplied.
        payload: Dict[str, Any] = {
            "to": f"91{whatsapp_number}",
            "recipient_name": recipient_name,
            "otp": otp,
            "expiry_minutes": settings.OTP_EXPIRY_SECONDS // 60,
        }

        try:
            with httpx.Client(timeout=settings.QIKCHAT_TIMEOUT_SECONDS) as client:
                response = client.post(
                    settings.QIKCHAT_API_URL,
                    json=payload,
                    headers=headers,
                )
            if response.status_code >= 400:
                logger.warning(
                    "QikChat API returned HTTP %s during OTP dispatch.",
                    response.status_code,
                )
                raise QikChatDeliveryError(
                    f"WhatsApp OTP gateway returned status {response.status_code}."
                )
        except httpx.HTTPError as exc:
            logger.warning("QikChat network error: %s", exc.__class__.__name__)
            raise QikChatDeliveryError(
                "Unable to reach QikChat WhatsApp API. Please try again shortly."
            ) from exc


def get_otp_sender() -> OtpSender:
    """FastAPI dependency returning the QikChat WhatsApp sender."""
    return QikChatClient()
