"""FastAPI authentication dependencies for LDAP user and Admin tokens with JWT revocation."""

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database import get_db
from app.models import AdminAccount, RevokedToken
from app.schemas import LdapUserProfile

bearer_scheme = HTTPBearer(auto_error=False)


def _is_token_revoked(db: Session, jti: str | None) -> bool:
    if not jti:
        return True
    row = db.execute(select(RevokedToken.id).where(RevokedToken.jti == jti)).first()
    return row is not None


def get_current_user_payload(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[LdapUserProfile, dict]:
    """Require a valid, unrevoked LDAP-issued user JWT and return (profile, claims)."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in with your IITM LDAP credentials.",
        )
    payload = decode_access_token(credentials.credentials, expected_type="user")
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session. Please sign in again.",
        )
    if _is_token_revoked(db, payload.get("jti")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
        )
    user = LdapUserProfile(
        username=payload["sub"],
        name=payload.get("name"),
        email=payload.get("email"),
        designation=payload.get("designation"),
    )
    return user, payload


def get_current_ldap_user(
    user_and_payload: tuple[LdapUserProfile, dict] = Depends(get_current_user_payload),
) -> LdapUserProfile:
    """Return the authenticated LDAP user profile."""
    return user_and_payload[0]


def get_current_admin_payload(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[AdminAccount, dict]:
    """Validate an active, unrevoked Admin JWT and return (AdminAccount, claims)."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin authentication required.",
        )
    payload = decode_access_token(credentials.credentials, expected_type="admin")
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired admin session.",
        )
    if _is_token_revoked(db, payload.get("jti")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin session has been revoked. Please sign in again.",
        )
    admin = db.execute(
        select(AdminAccount).where(
            AdminAccount.username == payload["sub"],
            AdminAccount.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin account not found or deactivated.",
        )
    return admin, payload


def get_current_admin(
    admin_and_payload: tuple[AdminAccount, dict] = Depends(get_current_admin_payload),
) -> AdminAccount:
    """Return the authenticated active AdminAccount."""
    return admin_and_payload[0]


def revoke_token_claims(db: Session, payload: dict) -> None:
    """Persist a JWT jti to revoked_tokens and prune already-expired entries."""
    jti = payload.get("jti")
    if not jti:
        return
    exp_raw = payload.get("exp")
    if isinstance(exp_raw, (int, float)):
        expires_at = datetime.fromtimestamp(exp_raw, tz=timezone.utc)
    elif isinstance(exp_raw, datetime):
        expires_at = exp_raw if exp_raw.tzinfo else exp_raw.replace(tzinfo=timezone.utc)
    else:
        expires_at = datetime.now(timezone.utc)

    existing = db.execute(select(RevokedToken.id).where(RevokedToken.jti == jti)).first()
    if existing is None:
        db.add(
            RevokedToken(
                jti=jti,
                token_type=str(payload.get("token_type", "unknown"))[:16],
                subject=str(payload.get("sub", "unknown"))[:100],
                expires_at=expires_at,
            )
        )
    # Opportunistic cleanup of expired denylist rows
    now = datetime.now(timezone.utc)
    expired = (
        db.execute(select(RevokedToken).where(RevokedToken.expires_at < now))
        .scalars()
        .all()
    )
    for item in expired:
        db.delete(item)
