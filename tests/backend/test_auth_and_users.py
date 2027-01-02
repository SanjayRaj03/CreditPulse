"""Comprehensive tests for Phase 5 Batch 2: auth, RBAC, tokens, rate limits, and users.

Runs against the separate PostgreSQL test database (`creditpulse_test`).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import create_db_engine, create_session_factory, get_db
from backend.app.main import create_app
from backend.app.models.entities import AuditLog, User
from scripts.create_first_admin import create_first_admin

TEST_JWT_SECRET = "test_only_hs256_secret_key_with_at_least_32_bytes_123456"
ADMIN_PW = "AdminStrongPass123!"
ANALYST_PW = "AnalystStrongPass123!"


@pytest.fixture(scope="module")
def migrated_engine():
    url = get_settings().test_database_url
    if "creditpulse_test" not in url:
        pytest.fail(f"Refusing to run DB tests against non-test database URL: {url}")

    engine = create_db_engine(url)
    prev = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = url
    try:
        alembic_cfg = Config("alembic.ini")
        command.upgrade(alembic_cfg, "head")
    finally:
        if prev is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = prev

    yield engine
    engine.dispose()


@pytest.fixture()
def ctx(migrated_engine):
    """Truncate tables and return (TestClient, session_factory) for each test."""
    with migrated_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_logs, system_settings, prediction_explanations, "
                "predictions, model_versions, financial_profiles, customers, users "
                "RESTART IDENTITY CASCADE"
            )
        )

    factory = create_session_factory(migrated_engine)
    settings = Settings(
        app_env="development",
        jwt_secret_key=TEST_JWT_SECRET,
        access_token_expire_minutes=30,
    )
    app = create_app(settings)

    def _override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)
    return client, factory


def _bootstrap_admin_and_analyst(client: TestClient, factory) -> tuple[str, str, int, int]:
    with factory() as s:
        admin = create_first_admin(
            s, email="admin@example.com", full_name="Morgan Vance", password=ADMIN_PW
        )
        admin_id = admin.id

    login_admin = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": ADMIN_PW}
    )
    assert login_admin.status_code == 200
    admin_token = login_admin.json()["access_token"]

    create_ca = client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "analyst@example.com",
            "full_name": "Taylor Reid",
            "role": "credit_analyst",
            "password": ANALYST_PW,
        },
    )
    assert create_ca.status_code == 201
    analyst_id = create_ca.json()["id"]

    login_ca = client.post(
        "/api/v1/auth/login", json={"email": "analyst@example.com", "password": ANALYST_PW}
    )
    assert login_ca.status_code == 200
    analyst_token = login_ca.json()["access_token"]

    return admin_token, analyst_token, admin_id, analyst_id


def test_first_admin_script_enforces_policy_and_runs_once(ctx) -> None:
    _, factory = ctx

    # Password shorter than 12 chars rejected
    with factory() as s:
        with pytest.raises(ValueError, match="at least 12"):
            create_first_admin(s, email="admin@example.com", full_name="A", password="short")

    # First run succeeds with Argon2 hash and audit entry
    with factory() as s:
        admin = create_first_admin(
            s, email="Admin@Example.com", full_name="Morgan Vance", password=ADMIN_PW
        )
        assert admin.email == "admin@example.com"
        assert admin.role == "admin"
        assert admin.password_hash.startswith("$argon2")
        audit = s.scalar(select(AuditLog).where(AuditLog.action == "first_admin_created"))
        assert audit is not None
        assert audit.user_id == admin.id

    # Second run refused because an Admin already exists
    with factory() as s:
        with pytest.raises(RuntimeError, match="already exists"):
            create_first_admin(
                s, email="admin2@example.com", full_name="Second Admin", password=ADMIN_PW
            )


def test_login_me_logout_and_no_password_hash_exposed(ctx) -> None:
    client, factory = ctx
    admin_token, analyst_token, _, _ = _bootstrap_admin_and_analyst(client, factory)

    # /auth/me works for both roles and never includes password_hash
    for tok, expected_role in ((admin_token, "admin"), (analyst_token, "credit_analyst")):
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
        assert me.status_code == 200
        body = me.json()
        assert body["role"] == expected_role
        assert "password_hash" not in body

    # Logout returns 204 and writes an audit entry
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {analyst_token}"})
    assert out.status_code == 204
    with factory() as s:
        log = s.scalar(select(AuditLog).where(AuditLog.action == "logout"))
        assert log is not None


def test_expired_tampered_and_missing_tokens_return_401(ctx) -> None:
    client, factory = ctx
    _, _, admin_id, _ = _bootstrap_admin_and_analyst(client, factory)

    # Missing token
    assert client.get("/api/v1/auth/me").status_code == 401

    # Expired HS256 token
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    expired_tok = jwt.encode(
        {"sub": str(admin_id), "iat": int((past - timedelta(minutes=30)).timestamp()), "exp": int(past.timestamp())},
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # Wrong signing secret (tampered signature)
    tampered_tok = jwt.encode(
        {
            "sub": str(admin_id),
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=30)).timestamp()),
        },
        "wrong_secret_key_for_tamper_test_32_bytes_long",
        algorithm="HS256",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"}).status_code == 401

    # alg=none attack must be rejected
    none_tok = jwt.encode(
        {
            "sub": str(admin_id),
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=30)).timestamp()),
        },
        key=None,
        algorithm="none",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {none_tok}"}).status_code == 401


def test_rbac_403_audit_logging_and_live_user_reload(ctx) -> None:
    client, factory = ctx
    admin_token, analyst_token, admin_id, analyst_id = _bootstrap_admin_and_analyst(client, factory)

    # Credit Analyst cannot access Admin user endpoints -> 403 + audit_logs row
    for method, path in (
        ("GET", "/api/v1/users"),
        ("GET", f"/api/v1/users/{admin_id}"),
        ("PATCH", f"/api/v1/users/{admin_id}"),
    ):
        resp = client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={"full_name": "Blocked"} if method == "PATCH" else None,
        )
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden"
        assert "request_id" in resp.json()

    with factory() as s:
        denied_count = s.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "access_denied", AuditLog.user_id == analyst_id
            )
        )
        assert denied_count == 3

    # Deactivating the analyst immediately invalidates their already-issued JWT (per-request reload)
    deact = client.patch(
        f"/api/v1/users/{analyst_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Existing analyst token now fails immediately with 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 401
    # Inactive user also cannot log in (same 401 message as invalid credentials)
    relogin = client.post(
        "/api/v1/auth/login", json={"email": "analyst@example.com", "password": ANALYST_PW}
    )
    assert relogin.status_code == 401
    assert relogin.json()["error"] == "invalid_credentials"


def test_last_active_admin_guardrail_and_user_validation(ctx) -> None:
    client, factory = ctx
    admin_token, _, admin_id, _ = _bootstrap_admin_and_analyst(client, factory)

    # Cannot deactivate or demote the sole active Admin -> 409
    r1 = client.patch(
        f"/api/v1/users/{admin_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    assert r1.status_code == 409
    assert r1.json()["error"] == "last_active_admin"

    r2 = client.patch(
        f"/api/v1/users/{admin_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role": "credit_analyst"},
    )
    assert r2.status_code == 409

    # Unknown extra field rejected with 422
    r_extra = client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "extra@example.com",
            "full_name": "Extra Field",
            "role": "credit_analyst",
            "password": ANALYST_PW,
            "unexpected_field": "boom",
        },
    )
    assert r_extra.status_code == 422

    # Duplicate email -> 409
    r_dup = client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "ADMIN@example.com",
            "full_name": "Dup",
            "role": "admin",
            "password": ANALYST_PW,
        },
    )
    assert r_dup.status_code == 409

    # Create a second active Admin, then demoting the first Admin succeeds
    r_admin2 = client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "admin2@example.com",
            "full_name": "Second Admin",
            "role": "admin",
            "password": ANALYST_PW,
        },
    )
    assert r_admin2.status_code == 201

    r_demote = client.patch(
        f"/api/v1/users/{admin_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role": "credit_analyst"},
    )
    assert r_demote.status_code == 200
    assert r_demote.json()["role"] == "credit_analyst"

    # First admin's already-issued JWT now immediately gets 403 on /users (reloaded from DB)
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403


def test_change_password_and_shared_email_rate_limit(ctx) -> None:
    client, factory = ctx
    _, analyst_token, _, _ = _bootstrap_admin_and_analyst(client, factory)

    # Short new password -> 422
    r_short = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {analyst_token}"},
        json={"current_password": ANALYST_PW, "new_password": "short"},
    )
    assert r_short.status_code == 422

    # Same as current -> 422
    r_same = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {analyst_token}"},
        json={"current_password": ANALYST_PW, "new_password": ANALYST_PW},
    )
    assert r_same.status_code == 422

    # 3 failed logins + 2 wrong current_password attempts = 5 -> 6th hits 429 on BOTH endpoints
    for _ in range(3):
        r = client.post("/api/v1/auth/login", json={"email": "analyst@example.com", "password": "WrongPassword123!"})
        assert r.status_code == 401
    for _ in range(2):
        r = client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={"current_password": "WrongPassword123!", "new_password": "NewStrongPassword999!"},
        )
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_current_password"

    # 6th attempt on change-password -> 429 with Retry-After
    r_429_cp = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {analyst_token}"},
        json={"current_password": ANALYST_PW, "new_password": "NewStrongPassword999!"},
    )
    assert r_429_cp.status_code == 429
    assert int(r_429_cp.headers["Retry-After"]) >= 1

    # Login for same email also returns 429
    r_429_login = client.post(
        "/api/v1/auth/login", json={"email": "analyst@example.com", "password": ANALYST_PW}
    )
    assert r_429_login.status_code == 429

    # Refused 429 attempts must NOT inflate the failure count in audit_logs (stays at 5)
    with factory() as s:
        cnt = s.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.attempted_email == "analyst@example.com",
                AuditLog.action.in_(("login_failed", "change_password_failed")),
            )
        )
        assert cnt == 5

    # Valid password change on a fresh user (admin) works end-to-end
    admin_login = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": ADMIN_PW}
    )
    admin_tok = admin_login.json()["access_token"]
    new_admin_pw = "BrandNewAdminPass456!"
    r_ok = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"current_password": ADMIN_PW, "new_password": new_admin_pw},
    )
    assert r_ok.status_code == 204
    assert client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": ADMIN_PW}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": new_admin_pw}).status_code == 200


def test_unknown_email_identical_responses_and_per_ip_limit(ctx) -> None:
    client, factory = ctx
    _bootstrap_admin_and_analyst(client, factory)

    # 5 failures on an unknown email -> identical 401, then identical 429 on 6th
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword123!"}
        )
        assert r.status_code == 401
        assert r.json()["error"] == "invalid_credentials"

    r6 = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword123!"}
    )
    assert r6.status_code == 429
    assert int(r6.headers["Retry-After"]) >= 1

    # Add 15 more failures across distinct unknown emails from the same IP -> total 20 per IP
    for i in range(15):
        r = client.post(
            "/api/v1/auth/login", json={"email": f"spray{i}@example.com", "password": "WrongPassword123!"}
        )
        assert r.status_code == 401

    # 21st attempt from a brand-new email on the same IP hits the 20-per-IP limit -> 429
    r_ip_429 = client.post(
        "/api/v1/auth/login", json={"email": "fresh@example.com", "password": "WrongPassword123!"}
    )
    assert r_ip_429.status_code == 429
    assert int(r_ip_429.headers["Retry-After"]) >= 1
