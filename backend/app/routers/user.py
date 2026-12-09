"""User portal routes: IITM LDAP login, WhatsApp OTP flow, attempt status, registration."""

from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limit_dependency
from app.core.security import create_access_token
from app.database import get_db
from app.deps import get_current_ldap_user, get_current_user_payload, revoke_token_claims
from app.schemas import (
    AttemptStatusResponse,
    LdapUserProfile,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    ResetOtpRequest,
    SendOtpRequest,
    VerifyOtpRequest,
)
from app.services.ldap_service import (
    LdapAuthError,
    LdapConfigError,
    LdapUnavailableError,
    LdapUserInfo,
    authenticate_iitm_ldap,
)
from app.services.otp_service import (
    build_attempt_status,
    complete_registration,
    reset_and_resend_otp,
    send_initial_otp,
    verify_user_otp,
)
from app.services.qikchat_service import OtpSender, get_otp_sender
from app.services.validators import normalize_and_validate_whatsapp

router = APIRouter(prefix="/api", tags=["User Portal"])


def get_ldap_authenticator() -> Callable[[str, str], LdapUserInfo]:
    """Dependency wrapper for IITM LDAP authentication (overridable in tests)."""
    return authenticate_iitm_ldap


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limit_dependency("ldap_login", "RATE_LIMIT_LDAP_LOGIN"))],
)
def ldap_login(
    data: LoginRequest,
    ldap_auth: Callable[[str, str], LdapUserInfo] = Depends(get_ldap_authenticator),
) -> LoginResponse:
    """Authenticate an IIT Madras user via institutional LDAP and issue a session token."""
    settings = get_settings()
    try:
        user_info = ldap_auth(data.username, data.password)
    except LdapAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except (LdapConfigError, LdapUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    token = create_access_token(
        subject=user_info.username,
        token_type="user",
        expires_minutes=settings.USER_TOKEN_EXPIRE_MINUTES,
        extra_claims={
            "name": user_info.name,
            "email": user_info.email,
            "designation": user_info.designation,
        },
    )
    return LoginResponse(
        access_token=token,
        user=LdapUserProfile(
            username=user_info.username,
            name=user_info.name,
            email=user_info.email,
            designation=user_info.designation,
        ),
    )


@router.get("/user/me", response_model=LdapUserProfile)
def get_me(current_user: LdapUserProfile = Depends(get_current_ldap_user)) -> LdapUserProfile:
    """Return the currently authenticated IITM LDAP user profile."""
    return current_user


@router.post("/user/logout")
def user_logout(
    user_and_payload: tuple[LdapUserProfile, dict] = Depends(get_current_user_payload),
    db: Session = Depends(get_db),
) -> dict:
    """Immediately revoke the current user Bearer JWT in PostgreSQL."""
    _, payload = user_and_payload
    revoke_token_claims(db, payload)
    db.commit()
    return {"status": "ok", "message": "Signed out successfully."}


@router.get("/user/attempt-status", response_model=AttemptStatusResponse)
@router.get("/user/block-status", response_model=AttemptStatusResponse)
def get_attempt_status(
    whatsapp_number: Optional[str] = Query(default=None),
    current_user: LdapUserProfile = Depends(get_current_ldap_user),
    db: Session = Depends(get_db),
) -> AttemptStatusResponse:
    """Return PostgreSQL-backed attempt counters, block state, and active OTP countdown."""
    clean_number: Optional[str] = None
    if whatsapp_number:
        try:
            clean_number = normalize_and_validate_whatsapp(whatsapp_number)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc

    return build_attempt_status(
        db=db,
        ldap_username=current_user.username,
        whatsapp_number=clean_number,
    )


@router.post(
    "/user/send-otp",
    response_model=AttemptStatusResponse,
    dependencies=[Depends(rate_limit_dependency("send_otp", "RATE_LIMIT_SEND_OTP"))],
)
def send_otp(
    data: SendOtpRequest,
    current_user: LdapUserProfile = Depends(get_current_ldap_user),
    db: Session = Depends(get_db),
    sender: OtpSender = Depends(get_otp_sender),
) -> AttemptStatusResponse:
    """Generate a hashed OTP, deliver via QikChat, and track state in PostgreSQL."""
    return send_initial_otp(
        db=db,
        ldap_username=current_user.username,
        name=data.name,
        email=str(data.email),
        designation=data.designation,
        whatsapp_number=data.whatsapp_number,
        sender=sender,
    )


@router.post(
    "/user/verify-otp",
    response_model=AttemptStatusResponse,
    dependencies=[Depends(rate_limit_dependency("verify_otp", "RATE_LIMIT_VERIFY_OTP"))],
)
def verify_otp(
    data: VerifyOtpRequest,
    current_user: LdapUserProfile = Depends(get_current_ldap_user),
    db: Session = Depends(get_db),
) -> AttemptStatusResponse:
    """Verify user-submitted OTP against PostgreSQL hash and enforce 3-attempt limit."""
    return verify_user_otp(
        db=db,
        ldap_username=current_user.username,
        whatsapp_number=data.whatsapp_number,
        otp=data.otp,
    )


@router.post(
    "/user/reset-otp",
    response_model=AttemptStatusResponse,
    dependencies=[Depends(rate_limit_dependency("reset_otp", "RATE_LIMIT_RESET_OTP"))],
)
@router.post(
    "/user/resend-otp",
    response_model=AttemptStatusResponse,
    dependencies=[Depends(rate_limit_dependency("reset_otp", "RATE_LIMIT_RESET_OTP"))],
)
def reset_otp(
    data: ResetOtpRequest,
    current_user: LdapUserProfile = Depends(get_current_ldap_user),
    db: Session = Depends(get_db),
    sender: OtpSender = Depends(get_otp_sender),
) -> AttemptStatusResponse:
    """Increment reset attempt count in PostgreSQL, invalidate prior OTP, and resend."""
    return reset_and_resend_otp(
        db=db,
        ldap_username=current_user.username,
        whatsapp_number=data.whatsapp_number,
        sender=sender,
        name=data.name,
        email=str(data.email) if data.email else None,
        designation=data.designation,
    )


@router.post("/user/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    data: RegisterRequest,
    current_user: LdapUserProfile = Depends(get_current_ldap_user),
    db: Session = Depends(get_db),
) -> RegisterResponse:
    """Complete user registration after backend-verified WhatsApp OTP confirmation."""
    registration = complete_registration(
        db=db,
        ldap_username=current_user.username,
        name=data.name,
        email=str(data.email),
        designation=data.designation,
        whatsapp_number=data.whatsapp_number,
    )
    return RegisterResponse(
        status="success",
        message="WhatsApp registration completed successfully.",
        registration_id=registration.id,
        registration_status=registration.registration_status,
    )
