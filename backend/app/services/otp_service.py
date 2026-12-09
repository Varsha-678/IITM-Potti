"""PostgreSQL-backed OTP generation, verification, reset limits, and blocking service."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import generate_secure_otp, hash_otp, verify_otp_hash
from app.models import OtpSession, Registration, UserAttempt
from app.schemas import AttemptStatusResponse
from app.services.qikchat_service import (
    OtpSender,
    QikChatConfigError,
    QikChatDeliveryError,
)

BLOCKED_MESSAGE = "Please contact Computer Centre to solve this problem."


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _remaining_seconds(expires_at: datetime, now: datetime) -> int:
    diff = int((_as_utc(expires_at) - now).total_seconds())
    return max(0, diff)


def _invalidate_active_otps(
    db: Session, ldap_username: str, whatsapp_number: Optional[str] = None
) -> None:
    conditions = [OtpSession.ldap_username == ldap_username, OtpSession.is_active.is_(True)]
    if whatsapp_number:
        stmt = (
            update(OtpSession)
            .where(
                or_(
                    OtpSession.ldap_username == ldap_username,
                    OtpSession.whatsapp_number == whatsapp_number,
                ),
                OtpSession.is_active.is_(True),
            )
            .values(is_active=False)
        )
    else:
        stmt = update(OtpSession).where(*conditions).values(is_active=False)
    db.execute(stmt)


def _find_locked_attempt(
    db: Session, ldap_username: str, whatsapp_number: Optional[str] = None
) -> Optional[UserAttempt]:
    """Lock UserAttempt row(s) with SELECT ... FOR UPDATE to prevent race conditions."""
    if whatsapp_number:
        matches = (
            db.execute(
                select(UserAttempt)
                .where(
                    or_(
                        UserAttempt.ldap_username == ldap_username,
                        UserAttempt.whatsapp_number == whatsapp_number,
                    )
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
    else:
        matches = (
            db.execute(
                select(UserAttempt)
                .where(UserAttempt.ldap_username == ldap_username)
                .with_for_update()
            )
            .scalars()
            .all()
        )

    if not matches:
        return None
    # Prefer a blocked row first so a second number cannot evade a block.
    for row in matches:
        if row.is_blocked:
            return row
    for row in matches:
        if row.ldap_username == ldap_username:
            return row
    return matches[0]


def _check_already_registered(
    db: Session,
    ldap_username: str,
    whatsapp_number: Optional[str] = None,
    email: Optional[str] = None,
) -> Optional[Registration]:
    filters = [Registration.ldap_username == ldap_username]
    if whatsapp_number:
        filters.append(Registration.whatsapp_number == whatsapp_number)
    if email:
        filters.append(Registration.email == email.lower())
    return db.execute(select(Registration).where(or_(*filters))).scalar_one_or_none()


def build_attempt_status(
    db: Session,
    ldap_username: str,
    whatsapp_number: Optional[str] = None,
    message: Optional[str] = None,
) -> AttemptStatusResponse:
    """Return authoritative attempt counts, block state, and OTP timer from PostgreSQL."""
    settings = get_settings()
    now = _utc_now()

    existing_reg = _check_already_registered(db, ldap_username, whatsapp_number)
    attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)

    effective_number = whatsapp_number or (attempt.whatsapp_number if attempt else None)
    active_session: Optional[OtpSession] = None
    if effective_number:
        active_session = (
            db.execute(
                select(OtpSession)
                .where(
                    OtpSession.ldap_username == ldap_username,
                    OtpSession.whatsapp_number == effective_number,
                    OtpSession.is_active.is_(True),
                )
                .order_by(OtpSession.created_at.desc())
            )
            .scalars()
            .first()
        )

    otp_active = False
    otp_verified = False
    expires_in = 0
    if active_session is not None:
        rem = _remaining_seconds(active_session.expires_at, now)
        if rem > 0:
            otp_active = True
            expires_in = rem
            otp_verified = bool(active_session.verified)
        elif active_session.verified and not active_session.used_for_registration:
            # Expired verified sessions cannot be reused either
            active_session.is_active = False
            db.commit()

    is_blocked = bool(attempt and attempt.is_blocked)
    return AttemptStatusResponse(
        ldap_username=ldap_username,
        whatsapp_number=effective_number,
        name=attempt.name if attempt else (existing_reg.name if existing_reg else None),
        email=attempt.email if attempt else (existing_reg.email if existing_reg else None),
        designation=(
            attempt.designation
            if attempt
            else (existing_reg.designation if existing_reg else None)
        ),
        otp_attempt_count=attempt.otp_attempt_count if attempt else 0,
        otp_max_attempts=settings.OTP_MAX_ATTEMPTS,
        reset_attempt_count=attempt.reset_attempt_count if attempt else 0,
        reset_max_attempts=settings.OTP_MAX_RESETS,
        is_blocked=is_blocked,
        blocked_reason=attempt.blocked_reason if attempt else None,
        otp_active=otp_active,
        otp_verified=otp_verified,
        expires_in_seconds=expires_in,
        already_registered=existing_reg is not None,
        registration_status=existing_reg.registration_status if existing_reg else None,
        message=BLOCKED_MESSAGE if is_blocked else message,
    )


def send_initial_otp(
    db: Session,
    ldap_username: str,
    name: str,
    email: str,
    designation: str,
    whatsapp_number: str,
    sender: OtpSender,
) -> AttemptStatusResponse:
    """Generate and deliver an initial WhatsApp OTP while enforcing DB limits."""
    settings = get_settings()
    now = _utc_now()
    clean_email = email.strip().lower()

    existing_reg = _check_already_registered(
        db, ldap_username=ldap_username, whatsapp_number=whatsapp_number, email=clean_email
    )
    if existing_reg is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A registration already exists for this IITM user, email, or WhatsApp number.",
        )

    attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)
    if attempt is not None:
        if attempt.is_blocked:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)
        if attempt.whatsapp_number != whatsapp_number:
            # Prevent another user's number collision
            collision = db.execute(
                select(UserAttempt).where(UserAttempt.whatsapp_number == whatsapp_number)
            ).scalar_one_or_none()
            if collision and collision.ldap_username != ldap_username:
                if collision.is_blocked:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE
                    )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This WhatsApp number is already associated with another active verification.",
                )
            attempt.whatsapp_number = whatsapp_number
        attempt.name = name
        attempt.email = clean_email
        attempt.designation = designation
    else:
        attempt = UserAttempt(
            ldap_username=ldap_username,
            whatsapp_number=whatsapp_number,
            name=name,
            email=clean_email,
            designation=designation,
            otp_attempt_count=0,
            reset_attempt_count=0,
            is_blocked=False,
        )
        try:
            with db.begin_nested():
                db.add(attempt)
                db.flush()
        except IntegrityError as exc:
            # Handle concurrent first-time requests racing to create the initial row
            attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)
            if attempt is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Concurrent OTP request conflict. Please try again.",
                ) from exc
            if attempt.is_blocked:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE
                ) from exc
            if attempt.ldap_username != ldap_username:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This WhatsApp number is already associated with another active verification.",
                ) from exc

    # Check if an OTP session already exists for this user/number
    existing_session = (
        db.execute(
            select(OtpSession)
            .where(
                OtpSession.ldap_username == ldap_username,
                OtpSession.whatsapp_number == whatsapp_number,
                OtpSession.is_active.is_(True),
            )
            .order_by(OtpSession.created_at.desc())
        )
        .scalars()
        .first()
    )
    if existing_session is not None and _remaining_seconds(existing_session.expires_at, now) > 0:
        db.commit()
        return build_attempt_status(
            db,
            ldap_username,
            whatsapp_number,
            message="An active OTP has already been sent. Use Reset/Resend OTP to request a new code.",
        )

    # Check if user already had a previous OTP cycle and is calling send-otp to bypass reset limits
    prior_any = db.execute(
        select(OtpSession.id).where(OtpSession.ldap_username == ldap_username).limit(1)
    ).first()
    if prior_any is not None:
        # Route repeat requests through reset counter so /send-otp cannot bypass 3-reset cap
        return reset_and_resend_otp(
            db=db,
            ldap_username=ldap_username,
            whatsapp_number=whatsapp_number,
            sender=sender,
            name=name,
            email=clean_email,
            designation=designation,
        )

    otp_code = generate_secure_otp(6)
    try:
        sender.send_otp(whatsapp_number=whatsapp_number, otp=otp_code, recipient_name=name)
    except QikChatConfigError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except QikChatDeliveryError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    session_row = OtpSession(
        ldap_username=ldap_username,
        whatsapp_number=whatsapp_number,
        otp_hash=hash_otp(otp_code, whatsapp_number),
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
        is_active=True,
        verified=False,
        used_for_registration=False,
    )
    db.add(session_row)
    db.commit()

    return build_attempt_status(
        db,
        ldap_username,
        whatsapp_number,
        message="OTP sent to your WhatsApp number. Valid for 3 minutes.",
    )


def reset_and_resend_otp(
    db: Session,
    ldap_username: str,
    whatsapp_number: str,
    sender: OtpSender,
    name: Optional[str] = None,
    email: Optional[str] = None,
    designation: Optional[str] = None,
) -> AttemptStatusResponse:
    """Increment reset counter in PostgreSQL, block at 3/3, or invalidate old OTP and resend."""
    settings = get_settings()
    now = _utc_now()

    existing_reg = _check_already_registered(db, ldap_username, whatsapp_number)
    if existing_reg is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Registration is already completed for this account.",
        )

    attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please request an initial OTP first.",
        )

    if attempt.is_blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)

    if name:
        attempt.name = name.strip()
    if email:
        attempt.email = email.strip().lower()
    if designation:
        attempt.designation = designation.strip()

    attempt.reset_attempt_count += 1
    _invalidate_active_otps(db, ldap_username, whatsapp_number)

    if attempt.reset_attempt_count >= settings.OTP_MAX_RESETS:
        attempt.is_blocked = True
        attempt.blocked_reason = (
            f"Maximum OTP reset attempts ({settings.OTP_MAX_RESETS}/{settings.OTP_MAX_RESETS}) reached"
        )
        attempt.blocked_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)

    otp_code = generate_secure_otp(6)
    recipient_name = attempt.name or ldap_username
    try:
        sender.send_otp(
            whatsapp_number=whatsapp_number, otp=otp_code, recipient_name=recipient_name
        )
    except QikChatConfigError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except QikChatDeliveryError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    new_session = OtpSession(
        ldap_username=ldap_username,
        whatsapp_number=whatsapp_number,
        otp_hash=hash_otp(otp_code, whatsapp_number),
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
        is_active=True,
        verified=False,
        used_for_registration=False,
    )
    db.add(new_session)
    db.commit()

    return build_attempt_status(
        db,
        ldap_username,
        whatsapp_number,
        message="A new OTP has been sent to your WhatsApp number. Previous OTPs are now invalid.",
    )


def verify_user_otp(
    db: Session,
    ldap_username: str,
    whatsapp_number: str,
    otp: str,
) -> AttemptStatusResponse:
    """Verify OTP against stored hash; enforce 3-minute expiry and 3-attempt blocking."""
    settings = get_settings()
    now = _utc_now()

    attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No OTP request found. Please send an OTP first.",
        )

    if attempt.is_blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)

    active_session = (
        db.execute(
            select(OtpSession)
            .where(
                OtpSession.ldap_username == ldap_username,
                OtpSession.whatsapp_number == whatsapp_number,
                OtpSession.is_active.is_(True),
            )
            .order_by(OtpSession.created_at.desc())
            .with_for_update()
        )
        .scalars()
        .first()
    )

    if active_session is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP session found. Please request or reset your OTP.",
        )

    if _as_utc(active_session.expires_at) <= now:
        active_session.is_active = False
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired after 3 minutes. Please use Reset / Resend OTP.",
        )

    if active_session.verified:
        return build_attempt_status(
            db,
            ldap_username,
            whatsapp_number,
            message="OTP already verified. You may now submit your registration.",
        )

    if not verify_otp_hash(otp, whatsapp_number, active_session.otp_hash):
        attempt.otp_attempt_count += 1
        if attempt.otp_attempt_count >= settings.OTP_MAX_ATTEMPTS:
            attempt.is_blocked = True
            attempt.blocked_reason = (
                f"Maximum OTP verification attempts ({settings.OTP_MAX_ATTEMPTS}/{settings.OTP_MAX_ATTEMPTS}) reached"
            )
            attempt.blocked_at = now
            active_session.is_active = False
            db.commit()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)

        db.commit()
        remaining = settings.OTP_MAX_ATTEMPTS - attempt.otp_attempt_count
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid OTP. {remaining} attempt(s) remaining.",
        )

    active_session.verified = True
    active_session.verified_at = now
    db.commit()

    return build_attempt_status(
        db,
        ldap_username,
        whatsapp_number,
        message="OTP verified successfully. You can now submit your registration.",
    )


def complete_registration(
    db: Session,
    ldap_username: str,
    name: str,
    email: str,
    designation: str,
    whatsapp_number: str,
) -> Registration:
    """Independently verify OTP completion and persist registration in PostgreSQL."""
    now = _utc_now()
    clean_email = email.strip().lower()

    attempt = _find_locked_attempt(db, ldap_username, whatsapp_number)
    if attempt and attempt.is_blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)

    existing = _check_already_registered(
        db, ldap_username=ldap_username, whatsapp_number=whatsapp_number, email=clean_email
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate registration is not allowed. This user or WhatsApp number is already registered.",
        )

    verified_session = (
        db.execute(
            select(OtpSession)
            .where(
                OtpSession.ldap_username == ldap_username,
                OtpSession.whatsapp_number == whatsapp_number,
                OtpSession.is_active.is_(True),
                OtpSession.verified.is_(True),
                OtpSession.used_for_registration.is_(False),
            )
            .order_by(OtpSession.created_at.desc())
            .with_for_update()
        )
        .scalars()
        .first()
    )

    if verified_session is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="WhatsApp OTP verification is required before submitting registration.",
        )

    if _as_utc(verified_session.expires_at) <= now:
        verified_session.is_active = False
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verified OTP session has expired. Please reset and verify a new OTP.",
        )

    registration = Registration(
        ldap_username=ldap_username,
        name=name.strip(),
        email=clean_email,
        designation=designation.strip(),
        whatsapp_number=whatsapp_number,
        registration_status="VERIFIED",
        is_verified=True,
        verified_at=verified_session.verified_at or now,
    )
    db.add(registration)
    db.flush()

    verified_session.registration_id = registration.id
    verified_session.used_for_registration = True
    verified_session.is_active = False
    db.commit()
    db.refresh(registration)
    return registration
