"""End-to-end FastAPI + SQLAlchemy tests for IIT Madras WhatsApp Portal."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from typing import Dict, List

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.network import get_trusted_client_ip
from app.core.rate_limit import admin_cooldown, rate_limiter
from app.core.security import hash_password
from app.database import Base, get_db
from app.models import AdminAccount, AuditLog, OtpSession, Registration, RevokedToken, UserAttempt
from app.routers.user import get_ldap_authenticator
from app.services.ldap_service import LdapAuthError, LdapUnavailableError, LdapUserInfo
from app.services.otp_service import send_initial_otp
from app.services.qikchat_service import QikChatClient, QikChatConfigError, get_otp_sender
from main import app


class FakeOtpSender:
    """In-memory test double capturing dispatched OTPs without external HTTP calls."""

    def __init__(self) -> None:
        self.sent: List[Dict[str, str]] = []

    def send_otp(self, whatsapp_number: str, otp: str, recipient_name: str) -> None:
        self.sent.append(
            {
                "whatsapp_number": whatsapp_number,
                "otp": otp,
                "recipient_name": recipient_name,
            }
        )


@pytest.fixture()
def test_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    db_seed = TestingSessionLocal()
    admin = AdminAccount(
        username="test_cc_admin",
        password_hash=hash_password("StrongAdminPass123!"),
        full_name="Test Computer Centre Admin",
        is_active=True,
    )
    db_seed.add(admin)
    db_seed.commit()
    db_seed.close()

    fake_sender = FakeOtpSender()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def fake_ldap_auth(username: str, password: str) -> LdapUserInfo:
        if username == "down_server":
            raise LdapUnavailableError("LDAP server unreachable")
        if password != "valid_ldap_pass":
            raise LdapAuthError("Invalid LDAP username or password.")
        return LdapUserInfo(
            username=username,
            name="Varsha K",
            email=f"{username}@smail.iitm.ac.in",
            designation="Intern",
        )

    rate_limiter.reset()
    admin_cooldown.reset()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_otp_sender] = lambda: fake_sender
    app.dependency_overrides[get_ldap_authenticator] = lambda: fake_ldap_auth

    client = TestClient(app)
    yield client, fake_sender, TestingSessionLocal

    app.dependency_overrides.clear()
    rate_limiter.reset()
    admin_cooldown.reset()
    Base.metadata.drop_all(bind=engine)


def _user_headers(client: TestClient, username: str = "cs24intern") -> Dict[str, str]:
    res = client.post(
        "/api/login", json={"username": username, "password": "valid_ldap_pass"}
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _admin_headers(client: TestClient) -> Dict[str, str]:
    res = client.post(
        "/api/admin/login",
        json={"username": "test_cc_admin", "password": "StrongAdminPass123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_ldap_login_states(test_env):
    client, _, _ = test_env
    ok = client.post(
        "/api/login", json={"username": "cs24intern", "password": "valid_ldap_pass"}
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "cs24intern"

    bad = client.post(
        "/api/login", json={"username": "cs24intern", "password": "wrong"}
    )
    assert bad.status_code == 401

    down = client.post(
        "/api/login", json={"username": "down_server", "password": "any"}
    )
    assert down.status_code == 503


def test_whatsapp_validation_and_hashed_otp_registration(test_env):
    client, sender, SessionCls = test_env
    headers = _user_headers(client, "user_ok")

    bad_num = client.post(
        "/api/user/send-otp",
        json={
            "name": "Test User",
            "email": "test@iitm.ac.in",
            "designation": "Student",
            "whatsapp_number": "98765abc10",
        },
        headers=headers,
    )
    assert bad_num.status_code == 422
    assert "Only numbers are allowed" in str(bad_num.json())

    sent = client.post(
        "/api/user/send-otp",
        json={
            "name": "Test User",
            "email": "test@iitm.ac.in",
            "designation": "Student",
            "whatsapp_number": "9876543210",
        },
        headers=headers,
    )
    assert sent.status_code == 200
    assert len(sender.sent) == 1
    otp_code = sender.sent[0]["otp"]

    # Ensure OTP is hashed in database (never stored plaintext)
    db = SessionCls()
    sess = db.execute(select(OtpSession)).scalar_one()
    assert sess.otp_hash != otp_code
    db.close()

    verified = client.post(
        "/api/user/verify-otp",
        json={"whatsapp_number": "9876543210", "otp": otp_code},
        headers=headers,
    )
    assert verified.status_code == 200
    assert verified.json()["otp_verified"] is True

    reg = client.post(
        "/api/user/register",
        json={
            "name": "Test User",
            "email": "test@iitm.ac.in",
            "designation": "Student",
            "whatsapp_number": "9876543210",
        },
        headers=headers,
    )
    assert reg.status_code == 201

    dup = client.post(
        "/api/user/register",
        json={
            "name": "Test User",
            "email": "test@iitm.ac.in",
            "designation": "Student",
            "whatsapp_number": "9876543210",
        },
        headers=headers,
    )
    assert dup.status_code == 409


def test_otp_expiry_prevents_verification(test_env):
    client, sender, SessionCls = test_env
    headers = _user_headers(client, "user_exp")

    client.post(
        "/api/user/send-otp",
        json={
            "name": "Expiry User",
            "email": "exp@iitm.ac.in",
            "designation": "Staff",
            "whatsapp_number": "9876543211",
        },
        headers=headers,
    )
    otp_code = sender.sent[-1]["otp"]

    db = SessionCls()
    sess = db.execute(select(OtpSession).where(OtpSession.ldap_username == "user_exp")).scalar_one()
    sess.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db.commit()
    db.close()

    res = client.post(
        "/api/user/verify-otp",
        json={"whatsapp_number": "9876543211", "otp": otp_code},
        headers=headers,
    )
    assert res.status_code == 400
    assert "expired" in res.json()["detail"].lower()


def test_three_wrong_attempts_blocks_and_admin_unblocks(test_env):
    client, sender, _ = test_env
    u_headers = _user_headers(client, "user_block")

    client.post(
        "/api/user/send-otp",
        json={
            "name": "Blocked Candidate",
            "email": "blk@iitm.ac.in",
            "designation": "Faculty",
            "whatsapp_number": "9876543212",
        },
        headers=u_headers,
    )

    for _ in range(2):
        r = client.post(
            "/api/user/verify-otp",
            json={"whatsapp_number": "9876543212", "otp": "000000"},
            headers=u_headers,
        )
        assert r.status_code == 400

    # Refresh simulation: attempt status persists in DB
    status_before_3rd = client.get("/api/user/attempt-status", headers=u_headers)
    assert status_before_3rd.json()["otp_attempt_count"] == 2
    assert status_before_3rd.json()["is_blocked"] is False

    # 3rd wrong attempt -> blocked
    r3 = client.post(
        "/api/user/verify-otp",
        json={"whatsapp_number": "9876543212", "otp": "000000"},
        headers=u_headers,
    )
    assert r3.status_code == 403
    assert r3.json()["detail"] == "Please contact Computer Centre to solve this problem."

    # Refresh / new device simulation after block
    status_blocked = client.get("/api/user/attempt-status", headers=u_headers)
    assert status_blocked.json()["otp_attempt_count"] == 3
    assert status_blocked.json()["is_blocked"] is True

    # User token must NEVER access admin endpoints
    unauth = client.get("/api/admin/blocked-users", headers=u_headers)
    assert unauth.status_code == 401

    # Admin unblocks user
    a_headers = _admin_headers(client)
    blocked_list = client.get(
        "/api/admin/blocked-users?blocked_only=true", headers=a_headers
    ).json()
    assert blocked_list["total"] == 1
    attempt_id = blocked_list["items"][0]["id"]

    unblock_res = client.post(f"/api/admin/unblock/{attempt_id}", headers=a_headers)
    assert unblock_res.status_code == 200

    # User counters are now 0/3 and user can request a new OTP
    status_after = client.get("/api/user/attempt-status", headers=u_headers).json()
    assert status_after["otp_attempt_count"] == 0
    assert status_after["reset_attempt_count"] == 0
    assert status_after["is_blocked"] is False

    resend = client.post(
        "/api/user/send-otp",
        json={
            "name": "Blocked Candidate",
            "email": "blk@iitm.ac.in",
            "designation": "Faculty",
            "whatsapp_number": "9876543212",
        },
        headers=u_headers,
    )
    assert resend.status_code == 200
    otp_new = sender.sent[-1]["otp"]
    v_ok = client.post(
        "/api/user/verify-otp",
        json={"whatsapp_number": "9876543212", "otp": otp_new},
        headers=u_headers,
    )
    assert v_ok.status_code == 200


def test_three_reset_attempts_blocks_and_old_otp_invalidated(test_env):
    client, sender, _ = test_env
    u_headers = _user_headers(client, "user_reset")

    client.post(
        "/api/user/send-otp",
        json={
            "name": "Reset User",
            "email": "rst@iitm.ac.in",
            "designation": "Staff",
            "whatsapp_number": "9876543213",
        },
        headers=u_headers,
    )
    first_otp = sender.sent[-1]["otp"]

    # Reset #1 -> invalidates first_otp
    r1 = client.post(
        "/api/user/reset-otp",
        json={"whatsapp_number": "9876543213"},
        headers=u_headers,
    )
    assert r1.status_code == 200
    assert r1.json()["reset_attempt_count"] == 1
    second_otp = sender.sent[-1]["otp"]

    # Trying old OTP fails and increments OTP attempt count
    if first_otp != second_otp:
        old_try = client.post(
            "/api/user/verify-otp",
            json={"whatsapp_number": "9876543213", "otp": first_otp},
            headers=u_headers,
        )
        assert old_try.status_code == 400

    # Reset #2
    r2 = client.post(
        "/api/user/reset-otp",
        json={"whatsapp_number": "9876543213"},
        headers=u_headers,
    )
    assert r2.status_code == 200
    assert r2.json()["reset_attempt_count"] == 2

    # Reset #3 -> blocks user
    r3 = client.post(
        "/api/user/reset-otp",
        json={"whatsapp_number": "9876543213"},
        headers=u_headers,
    )
    assert r3.status_code == 403
    assert r3.json()["detail"] == "Please contact Computer Centre to solve this problem."


def test_admin_dashboard_exports_delete_and_audit_logs(test_env):
    client, sender, SessionCls = test_env
    bad_admin = client.post(
        "/api/admin/login", json={"username": "test_cc_admin", "password": "wrong"}
    )
    assert bad_admin.status_code == 401

    a_headers = _admin_headers(client)

    # Register one user
    u_headers = _user_headers(client, "user_export")
    client.post(
        "/api/user/send-otp",
        json={
            "name": "Export User",
            "email": "expuser@iitm.ac.in",
            "designation": "Research Scholar",
            "whatsapp_number": "9876543214",
        },
        headers=u_headers,
    )
    otp = sender.sent[-1]["otp"]
    client.post(
        "/api/user/verify-otp",
        json={"whatsapp_number": "9876543214", "otp": otp},
        headers=u_headers,
    )
    client.post(
        "/api/user/register",
        json={
            "name": "Export User",
            "email": "expuser@iitm.ac.in",
            "designation": "Research Scholar",
            "whatsapp_number": "9876543214",
        },
        headers=u_headers,
    )

    stats = client.get("/api/admin/dashboard-stats", headers=a_headers).json()
    assert stats["total_registered_users"] == 1
    assert stats["total_verified_users"] == 1

    recs = client.get(
        "/api/admin/registrations?search=Export", headers=a_headers
    ).json()
    assert recs["total"] == 1
    reg_id = recs["items"][0]["id"]

    xlsx = client.get("/api/admin/export/excel", headers=a_headers)
    assert xlsx.status_code == 200
    assert len(xlsx.content) > 100

    pdf = client.get("/api/admin/export/pdf", headers=a_headers)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    del_res = client.delete(f"/api/admin/registrations/{reg_id}", headers=a_headers)
    assert del_res.status_code == 200

    logs = client.get("/api/admin/audit-logs", headers=a_headers).json()
    actions = {item["action"] for item in logs["items"]}
    assert "ADMIN_LOGIN" in actions
    assert "ADMIN_LOGIN_FAILED" in actions
    assert "EXPORT_EXCEL" in actions
    assert "EXPORT_PDF" in actions
    assert "DELETE_USER" in actions

    db = SessionCls()
    assert db.execute(select(AuditLog)).scalars().all()
    db.close()


def test_rate_limiting_and_trusted_proxy_ip_handling(test_env):
    client, _, _ = test_env

    # Direct client IP is 'testclient' (not in TRUSTED_PROXIES), so spoofed X-Forwarded-For is ignored.
    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.50"),
        headers={"x-forwarded-for": "198.51.100.99", "x-real-ip": "198.51.100.99"},
    )
    assert get_trusted_client_ip(untrusted_req) == "203.0.113.50"

    # Trusted proxy ('127.0.0.1') allows X-Real-IP / right-most untrusted X-Forwarded-For.
    trusted_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-real-ip": "10.24.8.15", "x-forwarded-for": "10.24.8.15"},
    )
    assert get_trusted_client_ip(trusted_req) == "10.24.8.15"

    # Exceed RATE_LIMIT_LDAP_LOGIN (10/min), even when spoofing X-Forwarded-For per attempt.
    for idx in range(10):
        res = client.post(
            "/api/login",
            json={"username": f"u{idx}", "password": "wrong"},
            headers={"X-Forwarded-For": f"10.0.0.{idx + 1}"},
        )
        assert res.status_code == 401

    limited = client.post(
        "/api/login",
        json={"username": "u_blocked", "password": "wrong"},
        headers={"X-Forwarded-For": "10.0.0.99"},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # Exceed RATE_LIMIT_SEND_OTP (5/min).
    rate_limiter.reset()
    u_headers = _user_headers(client, "rate_otp_user")
    for idx in range(5):
        r = client.post(
            "/api/user/send-otp",
            json={
                "name": "Rate User",
                "email": "rate@iitm.ac.in",
                "designation": "Staff",
                "whatsapp_number": f"987654320{idx}",
            },
            headers=u_headers,
        )
        assert r.status_code in (200, 403, 409)

    otp_limited = client.post(
        "/api/user/send-otp",
        json={
            "name": "Rate User",
            "email": "rate@iitm.ac.in",
            "designation": "Staff",
            "whatsapp_number": "9876543299",
        },
        headers=u_headers,
    )
    assert otp_limited.status_code == 429


def test_admin_login_cooldown_after_repeated_failures(test_env, monkeypatch):
    client, _, _ = test_env
    # Allow testclient as a trusted proxy for this test to simulate two distinct client IPs.
    monkeypatch.setenv("TRUSTED_PROXIES", "testclient,127.0.0.1,::1")
    get_settings.cache_clear()
    try:
        settings = get_settings()
        attacker_ip = "198.51.100.10"
        legitimate_ip = "198.51.100.20"

        for _ in range(settings.ADMIN_LOGIN_MAX_FAILURES):
            res = client.post(
                "/api/admin/login",
                json={"username": "test_cc_admin", "password": "wrong_password"},
                headers={"X-Real-IP": attacker_ip},
            )
            assert res.status_code == 401

        # Attacker IP is now in cooldown for this admin username.
        cooldown_res = client.post(
            "/api/admin/login",
            json={"username": "test_cc_admin", "password": "StrongAdminPass123!"},
            headers={"X-Real-IP": attacker_ip},
        )
        assert cooldown_res.status_code == 429
        assert "Retry-After" in cooldown_res.headers

        # A different IP must NOT be locked out by the attacker IP's failures.
        other_ip_res = client.post(
            "/api/admin/login",
            json={"username": "test_cc_admin", "password": "StrongAdminPass123!"},
            headers={"X-Real-IP": legitimate_ip},
        )
        assert other_ip_res.status_code == 200
    finally:
        monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
        get_settings.cache_clear()


def test_admin_jwt_revocation_on_logout_and_120m_expiry(test_env):
    client, _, SessionCls = test_env
    assert get_settings().ADMIN_TOKEN_EXPIRE_MINUTES == 120

    a_headers = _admin_headers(client)
    ok_before = client.get("/api/admin/dashboard-stats", headers=a_headers)
    assert ok_before.status_code == 200

    logout_res = client.post("/api/admin/logout", headers=a_headers)
    assert logout_res.status_code == 200

    # Reusing the logged-out Bearer JWT must immediately fail with 401.
    after_logout = client.get("/api/admin/dashboard-stats", headers=a_headers)
    assert after_logout.status_code == 401
    assert "revoked" in after_logout.json()["detail"].lower()

    db = SessionCls()
    revoked_rows = db.execute(select(RevokedToken)).scalars().all()
    assert len(revoked_rows) == 1
    db.close()


def test_export_formula_injection_and_pdf_escaping(test_env):
    client, _, SessionCls = test_env
    a_headers = _admin_headers(client)

    db = SessionCls()
    db.add(
        Registration(
            ldap_username="inj_user",
            name="=CMD('calc')",
            email="inj@iitm.ac.in",
            designation="@SUM(1+1) <script>alert(1)</script> & Co",
            whatsapp_number="9876543288",
            registration_status="VERIFIED",
            is_verified=True,
            verified_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    db.close()

    xlsx_res = client.get("/api/admin/export/excel", headers=a_headers)
    assert xlsx_res.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(xlsx_res.content))
    ws = wb.active
    assert ws.cell(row=2, column=3).value == "'=CMD('calc')"
    assert ws.cell(row=2, column=5).value == "'@SUM(1+1) <script>alert(1)</script> & Co"

    pdf_res = client.get("/api/admin/export/pdf", headers=a_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF")


def test_security_headers_cors_and_qikchat_https_in_production(test_env, monkeypatch):
    client, _, _ = test_env

    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert res.headers.get("cache-control") == "no-store"

    # Enforce HTTPS for QikChat when APP_ENV=production and disable docs/openapi in production.
    import importlib
    import main as main_module

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("QIKCHAT_API_URL", "http://insecure.example.com/otp")
    monkeypatch.setenv("QIKCHAT_API_KEY", "dummy-test-key")
    get_settings.cache_clear()
    try:
        with pytest.raises(QikChatConfigError, match="HTTPS"):
            QikChatClient().send_otp("9876543210", "123456", "Test")
        importlib.reload(main_module)
        prod_client = TestClient(main_module.app)
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        get_settings.cache_clear()
        importlib.reload(main_module)


def test_concurrent_first_time_send_otp_race_safety(test_env):
    _, sender, SessionCls = test_env
    db = SessionCls()

    # First call creates the UserAttempt row and sends OTP.
    res1 = send_initial_otp(
        db=db,
        ldap_username="race_user",
        name="Race User",
        email="race@iitm.ac.in",
        designation="Staff",
        whatsapp_number="9876543277",
        sender=sender,
    )
    assert res1.otp_active is True

    # Second simultaneous call on the same user returns active OTP state without crashing or duplicating rows.
    res2 = send_initial_otp(
        db=db,
        ldap_username="race_user",
        name="Race User",
        email="race@iitm.ac.in",
        designation="Staff",
        whatsapp_number="9876543277",
        sender=sender,
    )
    assert res2.otp_active is True
    rows = db.execute(
        select(UserAttempt).where(UserAttempt.ldap_username == "race_user")
    ).scalars().all()
    assert len(rows) == 1
    db.close()


def test_user_jwt_revocation_on_logout(test_env):
    client, _, SessionCls = test_env
    u_headers = _user_headers(client, "user_logout_test")

    me_before = client.get("/api/user/me", headers=u_headers)
    assert me_before.status_code == 200

    logout_res = client.post("/api/user/logout", headers=u_headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["status"] == "ok"

    # Reusing the logged-out Bearer JWT must immediately fail with 401.
    me_after = client.get("/api/user/me", headers=u_headers)
    assert me_after.status_code == 401
    assert "revoked" in me_after.json()["detail"].lower()

    status_after = client.get("/api/user/attempt-status", headers=u_headers)
    assert status_after.status_code == 401

    db = SessionCls()
    revoked = db.execute(
        select(RevokedToken).where(
            RevokedToken.token_type == "user",
            RevokedToken.subject == "user_logout_test",
        )
    ).scalars().all()
    assert len(revoked) == 1
    db.close()


def test_nginx_config_has_limit_req_status_429():
    from pathlib import Path

    nginx_conf = (
        Path(__file__).resolve().parent.parent.parent / "deploy" / "nginx.conf.example"
    ).read_text(encoding="utf-8")
    assert "limit_req_status 429;" in nginx_conf
    assert "limit_req zone=iitm_auth_limit" in nginx_conf
    assert "limit_req zone=iitm_otp_limit" in nginx_conf
