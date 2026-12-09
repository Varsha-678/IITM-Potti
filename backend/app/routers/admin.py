"""Admin portal routes: authentication, KPIs, records, exports, unblock/reset/delete, audit logs."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import asc, desc, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.network import get_trusted_client_ip
from app.core.rate_limit import admin_cooldown, rate_limit_dependency
from app.core.security import create_access_token, verify_password
from app.database import get_db
from app.deps import get_current_admin, get_current_admin_payload, revoke_token_claims
from app.models import AdminAccount, AuditLog, OtpSession, Registration, UserAttempt
from app.schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    AdminProfile,
    AuditLogOut,
    AuditLogsListResponse,
    BlockedUserOut,
    BlockedUsersListResponse,
    DashboardStatsResponse,
    RegistrationRecordOut,
    RegistrationsListResponse,
)
from app.services.export_service import (
    generate_registrations_excel,
    generate_registrations_pdf,
)

router = APIRouter(prefix="/api/admin", tags=["Admin Portal"])


def _client_ip(request: Request) -> Optional[str]:
    return get_trusted_client_ip(request)


def _record_audit(
    db: Session,
    admin_username: str,
    action: str,
    description: str,
    admin_id: Optional[int] = None,
    target_user: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> None:
    db.add(
        AuditLog(
            admin_id=admin_id,
            admin_username=admin_username,
            action=action,
            target_user=target_user,
            description=description,
            ip_address=ip_address,
        )
    )


@router.post(
    "/login",
    response_model=AdminLoginResponse,
    dependencies=[Depends(rate_limit_dependency("admin_login", "RATE_LIMIT_ADMIN_LOGIN"))],
)
def admin_login(
    data: AdminLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AdminLoginResponse:
    """Authenticate an administrator using bcrypt password hashes stored in PostgreSQL."""
    settings = get_settings()
    clean_user = data.username.strip()
    client_ip = _client_ip(request) or "unknown"

    admin_cooldown.ensure_not_locked(clean_user or "unknown", client_ip)

    admin = db.execute(
        select(AdminAccount).where(AdminAccount.username == clean_user)
    ).scalar_one_or_none()

    if admin is None or not admin.is_active or not verify_password(data.password, admin.password_hash):
        admin_cooldown.record_failure(clean_user or "unknown", client_ip)
        _record_audit(
            db=db,
            admin_id=admin.id if admin else None,
            admin_username=clean_user or "unknown",
            action="ADMIN_LOGIN_FAILED",
            description="Failed admin login attempt.",
            ip_address=client_ip,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password. Please try again.",
        )

    admin_cooldown.clear_failures(clean_user, client_ip)
    admin.last_login_at = datetime.now(timezone.utc)
    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="ADMIN_LOGIN",
        description=f"Admin '{admin.username}' signed in.",
        ip_address=client_ip,
    )
    db.commit()

    token = create_access_token(
        subject=admin.username,
        token_type="admin",
        expires_minutes=settings.ADMIN_TOKEN_EXPIRE_MINUTES,
        extra_claims={"admin_id": admin.id, "full_name": admin.full_name},
    )
    return AdminLoginResponse(
        access_token=token,
        admin=AdminProfile(id=admin.id, username=admin.username, full_name=admin.full_name),
    )


@router.post("/logout")
def admin_logout(
    request: Request,
    admin_and_payload: tuple[AdminAccount, dict] = Depends(get_current_admin_payload),
    db: Session = Depends(get_db),
) -> dict:
    """Immediately revoke the current admin JWT and record logout in audit logs."""
    admin, payload = admin_and_payload
    revoke_token_claims(db, payload)
    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="ADMIN_LOGOUT",
        description=f"Admin '{admin.username}' logged out.",
        ip_address=_client_ip(request),
    )
    db.commit()
    return {"status": "ok", "message": "Logged out successfully."}


@router.get("/dashboard-stats", response_model=DashboardStatsResponse)
def get_dashboard_stats(
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> DashboardStatsResponse:
    """Return real-time KPI counts from PostgreSQL."""
    total_registered = db.execute(select(func.count(Registration.id))).scalar_one()
    total_verified = db.execute(
        select(func.count(Registration.id)).where(Registration.is_verified.is_(True))
    ).scalar_one()
    blocked_users = db.execute(
        select(func.count(UserAttempt.id)).where(UserAttempt.is_blocked.is_(True))
    ).scalar_one()

    # Pending registrations: unblocked attempts that have not yet submitted final registration
    # plus any unverified registration rows.
    registered_usernames_subquery = select(Registration.ldap_username)
    pending_attempts = db.execute(
        select(func.count(UserAttempt.id)).where(
            UserAttempt.is_blocked.is_(False),
            UserAttempt.ldap_username.notin_(registered_usernames_subquery),
        )
    ).scalar_one()
    unverified_regs = db.execute(
        select(func.count(Registration.id)).where(Registration.is_verified.is_(False))
    ).scalar_one()

    return DashboardStatsResponse(
        total_registered_users=total_registered,
        total_verified_users=total_verified,
        blocked_users=blocked_users,
        pending_registrations=pending_attempts + unverified_regs,
    )


def _apply_registration_filters(
    stmt,
    search: Optional[str],
    status_filter: Optional[str],
    designation: Optional[str],
):
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Registration.name.ilike(term),
                Registration.email.ilike(term),
                Registration.whatsapp_number.ilike(term),
                Registration.ldap_username.ilike(term),
            )
        )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(Registration.registration_status == status_filter.upper())
    if designation and designation.upper() != "ALL":
        stmt = stmt.where(Registration.designation.ilike(f"%{designation.strip()}%"))
    return stmt


@router.get("/registrations", response_model=RegistrationsListResponse)
def list_registrations(
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    designation: Optional[str] = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> RegistrationsListResponse:
    """List, search, filter, sort, and paginate user registration records."""
    sortable_columns = {
        "id": Registration.id,
        "name": Registration.name,
        "email": Registration.email,
        "whatsapp_number": Registration.whatsapp_number,
        "designation": Registration.designation,
        "created_at": Registration.created_at,
    }
    sort_col = sortable_columns.get(sort_by, Registration.created_at)
    order_fn = asc if sort_dir.lower() == "asc" else desc

    count_stmt = _apply_registration_filters(
        select(func.count(Registration.id)), search, status_filter, designation
    )
    total = db.execute(count_stmt).scalar_one()

    query_stmt = _apply_registration_filters(
        select(Registration), search, status_filter, designation
    )
    query_stmt = (
        query_stmt.order_by(order_fn(sort_col))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.execute(query_stmt).scalars().all()

    return RegistrationsListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[RegistrationRecordOut.model_validate(r) for r in rows],
    )


@router.get("/registrations/{registration_id}", response_model=RegistrationRecordOut)
def get_registration_detail(
    registration_id: int,
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> RegistrationRecordOut:
    """Return full details of a single registration record."""
    rec = db.get(Registration, registration_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Registration record not found."
        )
    return RegistrationRecordOut.model_validate(rec)


@router.get("/blocked-users", response_model=BlockedUsersListResponse)
def list_blocked_or_attempted_users(
    blocked_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> BlockedUsersListResponse:
    """Return users with OTP/reset attempt records and blocked status."""
    stmt = select(UserAttempt)
    if blocked_only:
        stmt = stmt.where(UserAttempt.is_blocked.is_(True))
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                UserAttempt.name.ilike(term),
                UserAttempt.email.ilike(term),
                UserAttempt.whatsapp_number.ilike(term),
                UserAttempt.ldap_username.ilike(term),
            )
        )
    stmt = stmt.order_by(desc(UserAttempt.is_blocked), desc(UserAttempt.updated_at))
    rows = db.execute(stmt).scalars().all()
    return BlockedUsersListResponse(
        total=len(rows),
        items=[BlockedUserOut.model_validate(r) for r in rows],
    )


@router.post("/unblock/{attempt_id}")
@router.post("/reset-counters/{attempt_id}")
def unblock_and_reset_user(
    attempt_id: int,
    request: Request,
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Reset both OTP & reset counters to 0, clear blocked status, invalidate old OTPs, and audit."""
    attempt = db.execute(
        select(UserAttempt).where(UserAttempt.id == attempt_id).with_for_update()
    ).scalar_one_or_none()
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User attempt record not found."
        )

    was_blocked = attempt.is_blocked
    prev_otp = attempt.otp_attempt_count
    prev_reset = attempt.reset_attempt_count

    attempt.otp_attempt_count = 0
    attempt.reset_attempt_count = 0
    attempt.is_blocked = False
    attempt.blocked_reason = None
    attempt.blocked_at = None

    # Invalidate any old OTP sessions for this user/number
    db.execute(
        update(OtpSession)
        .where(
            or_(
                OtpSession.ldap_username == attempt.ldap_username,
                OtpSession.whatsapp_number == attempt.whatsapp_number,
            ),
            OtpSession.is_active.is_(True),
        )
        .values(is_active=False)
    )

    action_name = "UNBLOCK_USER" if was_blocked else "RESET_COUNTERS"
    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action=action_name,
        target_user=f"{attempt.ldap_username} ({attempt.whatsapp_number})",
        description=(
            f"Reset counters from OTP {prev_otp}/3, Reset {prev_reset}/3 to 0/3 "
            f"(was_blocked={was_blocked})."
        ),
        ip_address=_client_ip(request),
    )
    db.commit()

    return {
        "status": "ok",
        "message": "User unblocked and attempt counters reset to 0/3.",
        "attempt_id": attempt.id,
    }


@router.delete("/users/{attempt_id}")
def delete_user_attempt_record(
    attempt_id: int,
    request: Request,
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Delete a user's attempt record (and linked OTP sessions) with audit logging."""
    attempt = db.execute(
        select(UserAttempt).where(UserAttempt.id == attempt_id).with_for_update()
    ).scalar_one_or_none()
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User record not found."
        )

    target_label = f"{attempt.ldap_username} ({attempt.whatsapp_number})"
    # Remove pending unlinked OTP sessions for this attempt
    sessions = (
        db.execute(
            select(OtpSession).where(
                OtpSession.ldap_username == attempt.ldap_username,
                OtpSession.registration_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for sess in sessions:
        db.delete(sess)

    # Also remove completed registration if present for this ldap user
    reg = db.execute(
        select(Registration).where(Registration.ldap_username == attempt.ldap_username)
    ).scalar_one_or_none()
    if reg is not None:
        db.delete(reg)

    db.delete(attempt)
    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="DELETE_USER",
        target_user=target_label,
        description=f"Deleted user attempt and registration records for {target_label}.",
        ip_address=_client_ip(request),
    )
    db.commit()
    return {"status": "ok", "message": "User record deleted successfully."}


@router.delete("/registrations/{registration_id}")
def delete_registration_record(
    registration_id: int,
    request: Request,
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Delete a specific registration record and record the action in audit logs."""
    reg = db.get(Registration, registration_id)
    if reg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Registration record not found."
        )

    target_label = f"{reg.ldap_username} ({reg.whatsapp_number})"
    attempt = db.execute(
        select(UserAttempt).where(UserAttempt.ldap_username == reg.ldap_username)
    ).scalar_one_or_none()
    if attempt is not None:
        db.delete(attempt)

    db.delete(reg)
    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="DELETE_USER",
        target_user=target_label,
        description=f"Deleted registration record #{registration_id} for {target_label}.",
        ip_address=_client_ip(request),
    )
    db.commit()
    return {"status": "ok", "message": "Registration deleted successfully."}


@router.get("/export/excel")
def export_registrations_excel(
    request: Request,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    designation: Optional[str] = Query(default=None),
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Export filtered registration records to an Excel (.xlsx) file."""
    stmt = _apply_registration_filters(
        select(Registration), search, status_filter, designation
    ).order_by(desc(Registration.created_at))
    records = db.execute(stmt).scalars().all()
    stream = generate_registrations_excel(records)

    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="EXPORT_EXCEL",
        description=f"Exported {len(records)} registration record(s) to Excel.",
        ip_address=_client_ip(request),
    )
    db.commit()

    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="iitm_whatsapp_registrations.xlsx"'},
    )


@router.get("/export/pdf")
def export_registrations_pdf(
    request: Request,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    designation: Optional[str] = Query(default=None),
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Export filtered registration records to a PDF report."""
    stmt = _apply_registration_filters(
        select(Registration), search, status_filter, designation
    ).order_by(desc(Registration.created_at))
    records = db.execute(stmt).scalars().all()
    stream = generate_registrations_pdf(records)

    _record_audit(
        db=db,
        admin_id=admin.id,
        admin_username=admin.username,
        action="EXPORT_PDF",
        description=f"Exported {len(records)} registration record(s) to PDF.",
        ip_address=_client_ip(request),
    )
    db.commit()

    return StreamingResponse(
        stream,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="iitm_whatsapp_registrations.pdf"'},
    )


@router.get("/audit-logs", response_model=AuditLogsListResponse)
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    admin: AdminAccount = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AuditLogsListResponse:
    """Return audit logs ordered newest-first."""
    stmt = select(AuditLog)
    if action and action.upper() != "ALL":
        stmt = stmt.where(AuditLog.action == action.upper())
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.admin_username.ilike(term),
                AuditLog.target_user.ilike(term),
                AuditLog.description.ilike(term),
            )
        )
    stmt = stmt.order_by(desc(AuditLog.created_at), desc(AuditLog.id)).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return AuditLogsListResponse(
        total=len(rows),
        items=[AuditLogOut.model_validate(r) for r in rows],
    )
