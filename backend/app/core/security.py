"""Cryptographic helpers for OTP generation/hashing, bcrypt passwords, and JWT tokens."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
from jose import JWTError, jwt

from app.core.config import get_settings


def _get_jwt_secret() -> str:
    settings = get_settings()
    if not settings.JWT_SECRET_KEY:
        raise RuntimeError("JWT_SECRET_KEY is not configured in backend/.env")
    return settings.JWT_SECRET_KEY


def _get_otp_secret() -> str:
    settings = get_settings()
    if not settings.OTP_HMAC_SECRET:
        raise RuntimeError("OTP_HMAC_SECRET is not configured in backend/.env")
    return settings.OTP_HMAC_SECRET


def generate_secure_otp(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP of the requested length."""
    upper = 10 ** length
    return f"{secrets.randbelow(upper):0{length}d}"


def hash_otp(otp: str, whatsapp_number: str) -> str:
    """Compute an HMAC-SHA256 digest binding the OTP to the normalized mobile number."""
    secret = _get_otp_secret().encode("utf-8")
    payload = f"{whatsapp_number}:{otp}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def verify_otp_hash(otp: str, whatsapp_number: str, expected_hash: str) -> bool:
    """Verify an OTP against its stored HMAC-SHA256 digest in constant time."""
    candidate = hash_otp(otp, whatsapp_number)
    return hmac.compare_digest(candidate, expected_hash)


def hash_password(password: str) -> str:
    """Hash a password securely with bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not password_hash:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    subject: str,
    token_type: str,
    expires_minutes: int,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """Issue a signed JWT with an explicit token_type ('user' or 'admin')."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": subject,
        "token_type": token_type,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
        "jti": secrets.token_hex(16),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, _get_jwt_secret(), algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str, expected_type: str) -> Optional[Dict[str, Any]]:
    """Decode and validate a JWT and enforce its expected token_type."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            _get_jwt_secret(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError:
        return None
    if payload.get("token_type") != expected_type or not payload.get("sub"):
        return None
    return payload
