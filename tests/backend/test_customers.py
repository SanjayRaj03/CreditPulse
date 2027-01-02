"""Tests for Phase 5 Batch 3: Customer Management (roles, validation, search, rollback, audit).

Runs against the separate PostgreSQL test database (`creditpulse_test`).
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import create_db_engine, create_session_factory, get_db
from backend.app.main import create_app
from backend.app.models.entities import AuditLog, Customer, FinancialProfile
from backend.app.repositories import customer_repo
from backend.app.schemas.customer import FinancialProfileInput
from backend.app.services import customer_service
from scripts.create_first_admin import create_first_admin

TEST_JWT_SECRET = "test_customers_hs256_secret_key_with_at_least_32_bytes_999"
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

    with factory() as s:
        create_first_admin(s, email="admin@example.com", full_name="Morgan Vance", password=ADMIN_PW)

    admin_tok = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": ADMIN_PW}
    ).json()["access_token"]

    client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "email": "analyst@example.com",
            "full_name": "Taylor Reid",
            "role": "credit_analyst",
            "password": ANALYST_PW,
        },
    )
    analyst_tok = client.post(
        "/api/v1/auth/login", json={"email": "analyst@example.com", "password": ANALYST_PW}
    ).json()["access_token"]

    return client, factory, admin_tok, analyst_tok


def _valid_profile_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "income_total": "185000.50",
        "loan_amount": "540000.00",
        "loan_annuity": "27500.25",
        "income_type": "Working",
        "education_type": "Higher education",
        "housing_type": "House / apartment",
        "owns_realty": True,
        "owns_car": False,
        "occupation_type": "Accountants",
        "no_employment_date": False,
        "employment_start_date": "2023-06-01",
    }
    payload.update(overrides)
    return payload


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_create_view_edit_replace_profile_and_no_financial_values_in_audit(ctx) -> None:
    client, factory, _, analyst_tok = ctx

    # Unauthenticated request rejected
    assert client.get("/api/v1/customers").status_code == 401

    # Credit Analyst creates a borrower with profile in one request
    create_resp = client.post(
        "/api/v1/customers",
        headers=_auth(analyst_tok),
        json={
            "customer_ref": "CP-001",
            "full_name": "Avery Mercer",
            "financial_profile": _valid_profile_payload(),
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    cust_id = created["id"]
    assert created["customer_ref"] == "CP-001"
    assert created["full_name"] == "Avery Mercer"
    assert created["financial_profile"]["income_total"] == "185000.50"
    assert created["latest_prediction"] is None

    # Duplicate customer_ref -> 409
    dup_resp = client.post(
        "/api/v1/customers",
        headers=_auth(analyst_tok),
        json={
            "customer_ref": "CP-001",
            "full_name": "Other Name",
            "financial_profile": _valid_profile_payload(),
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"] == "customer_ref_exists"

    # View detail
    detail = client.get(f"/api/v1/customers/{cust_id}", headers=_auth(analyst_tok))
    assert detail.status_code == 200
    assert detail.json()["financial_profile"]["occupation_type"] == "Accountants"

    # Missing customer -> 404
    assert client.get("/api/v1/customers/999999", headers=_auth(analyst_tok)).status_code == 404

    # Edit customer name
    patch_resp = client.patch(
        f"/api/v1/customers/{cust_id}",
        headers=_auth(analyst_tok),
        json={"full_name": "Avery M. Mercer"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["full_name"] == "Avery M. Mercer"

    # Replace financial profile (e.g., Pensioner with no_employment_date=True and null occupation)
    put_resp = client.put(
        f"/api/v1/customers/{cust_id}/financial-profile",
        headers=_auth(analyst_tok),
        json=_valid_profile_payload(
            income_total="95000.00",
            income_type="Pensioner",
            occupation_type=None,
            no_employment_date=True,
            employment_start_date=None,
        ),
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["income_type"] == "Pensioner"
    assert put_resp.json()["occupation_type"] is None
    assert put_resp.json()["no_employment_date"] is True
    assert put_resp.json()["employment_start_date"] is None

    # Audit logs must exist for create/update/profile replace and contain NO financial amounts
    with factory() as s:
        logs = list(
            s.scalars(
                select(AuditLog).where(
                    AuditLog.action.in_(
                        ("customer_created", "customer_updated", "financial_profile_updated")
                    )
                )
            ).all()
        )
        assert {l.action for l in logs} == {
            "customer_created",
            "customer_updated",
            "financial_profile_updated",
        }
        for log in logs:
            serialized = json.dumps(log.details)
            for forbidden in ("185000", "540000", "27500", "95000"):
                assert forbidden not in serialized


def test_validation_rules_amounts_categories_employment_xor_and_excluded_fields(ctx) -> None:
    client, _, _, analyst_tok = ctx
    tomorrow_utc = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()

    bad_profiles = [
        # Amount <= 0 and > 2 decimal places
        _valid_profile_payload(income_total="0"),
        _valid_profile_payload(loan_amount="-500.00"),
        _valid_profile_payload(loan_annuity="1234.567"),
        # Disallowed categories
        _valid_profile_payload(income_type="Businessman"),
        _valid_profile_payload(education_type="Doctorate"),
        _valid_profile_payload(housing_type="Villa"),
        _valid_profile_payload(occupation_type="Pilot"),
        # Employment XOR violations & future date
        _valid_profile_payload(no_employment_date=True, employment_start_date="2024-01-01"),
        _valid_profile_payload(no_employment_date=False, employment_start_date=None),
        _valid_profile_payload(no_employment_date=False, employment_start_date=tomorrow_utc),
        # Excluded / calculated fields must be rejected (extra="forbid")
        {**_valid_profile_payload(), "age": 35},
        {**_valid_profile_payload(), "code_gender": "F"},
        {**_valid_profile_payload(), "loan_to_income_ratio": 3.0},
    ]

    for idx, bad_prof in enumerate(bad_profiles):
        resp = client.post(
            "/api/v1/customers",
            headers=_auth(analyst_tok),
            json={
                "customer_ref": f"BAD-{idx}",
                "full_name": "Invalid Test",
                "financial_profile": bad_prof,
            },
        )
        assert resp.status_code == 422, f"Expected 422 for case {idx}, got {resp.status_code}: {resp.text}"


def test_search_wildcard_escaping_sorting_pagination_and_active_filter(ctx) -> None:
    client, _, admin_tok, analyst_tok = ctx

    samples = [
        ("REF-100", "Charlie Alpha"),
        ("REF-200", "Alice Beta"),
        ("REF_300", "Bob 50% Gamma"),
    ]
    ids = []
    for ref, name in samples:
        r = client.post(
            "/api/v1/customers",
            headers=_auth(analyst_tok),
            json={"customer_ref": ref, "full_name": name, "financial_profile": _valid_profile_payload()},
        )
        assert r.status_code == 201
        ids.append(r.json()["id"])

    # Pagination
    p1 = client.get("/api/v1/customers?page=1&page_size=2", headers=_auth(analyst_tok))
    assert p1.status_code == 200
    assert p1.json()["total"] == 3
    assert len(p1.json()["items"]) == 2

    # Case-insensitive search on name and ref
    s_name = client.get("/api/v1/customers?search=alice", headers=_auth(analyst_tok))
    assert [i["customer_ref"] for i in s_name.json()["items"]] == ["REF-200"]

    # Wildcard escaping: searching '%' must match ONLY "Bob 50% Gamma", not all rows
    s_pct = client.get("/api/v1/customers?search=%25", headers=_auth(analyst_tok))
    assert [i["customer_ref"] for i in s_pct.json()["items"]] == ["REF_300"]

    # Wildcard escaping: searching '_' must match ONLY "REF_300", not "REF-100"
    s_under = client.get("/api/v1/customers?search=_", headers=_auth(analyst_tok))
    assert [i["customer_ref"] for i in s_under.json()["items"]] == ["REF_300"]

    # Sort by full_name ascending; invalid sort -> 422
    sorted_resp = client.get("/api/v1/customers?sort=full_name", headers=_auth(analyst_tok))
    assert [i["full_name"] for i in sorted_resp.json()["items"]] == [
        "Alice Beta",
        "Bob 50% Gamma",
        "Charlie Alpha",
    ]
    assert client.get("/api/v1/customers?sort=income_total", headers=_auth(analyst_tok)).status_code == 422

    # Deactivate REF-100 as Admin -> default list (is_active=True) hides it
    assert client.post(f"/api/v1/customers/{ids[0]}/deactivate", headers=_auth(admin_tok)).status_code == 200
    active_list = client.get("/api/v1/customers", headers=_auth(analyst_tok))
    assert active_list.json()["total"] == 2
    inactive_list = client.get("/api/v1/customers?is_active=false", headers=_auth(analyst_tok))
    assert [i["customer_ref"] for i in inactive_list.json()["items"]] == ["REF-100"]


def test_deactivate_reactivate_admin_only_and_blocks_edits(ctx) -> None:
    client, factory, admin_tok, analyst_tok = ctx

    cust_id = client.post(
        "/api/v1/customers",
        headers=_auth(analyst_tok),
        json={
            "customer_ref": "CP-DEACT",
            "full_name": "Sam Quinn",
            "financial_profile": _valid_profile_payload(),
        },
    ).json()["id"]

    # Credit Analyst cannot deactivate or reactivate -> 403 + access_denied audit log
    assert client.post(f"/api/v1/customers/{cust_id}/deactivate", headers=_auth(analyst_tok)).status_code == 403
    assert client.post(f"/api/v1/customers/{cust_id}/reactivate", headers=_auth(analyst_tok)).status_code == 403
    with factory() as s:
        assert s.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "access_denied")) == 2

    # Admin deactivates customer
    deact = client.post(f"/api/v1/customers/{cust_id}/deactivate", headers=_auth(admin_tok))
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Editing name or replacing profile on inactive customer -> 409
    assert (
        client.patch(
            f"/api/v1/customers/{cust_id}",
            headers=_auth(analyst_tok),
            json={"full_name": "Blocked Edit"},
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"/api/v1/customers/{cust_id}/financial-profile",
            headers=_auth(analyst_tok),
            json=_valid_profile_payload(),
        ).status_code
        == 409
    )

    # Admin reactivates -> editing succeeds again
    react = client.post(f"/api/v1/customers/{cust_id}/reactivate", headers=_auth(admin_tok))
    assert react.status_code == 200
    assert react.json()["is_active"] is True
    assert (
        client.patch(
            f"/api/v1/customers/{cust_id}",
            headers=_auth(analyst_tok),
            json={"full_name": "Sam Quinn Updated"},
        ).status_code
        == 200
    )


def test_customer_and_profile_rollback_atomically_on_failure(ctx, monkeypatch) -> None:
    """If creating financial_profile fails, customer row must be rolled back too."""
    _, factory, _, _ = ctx

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated DB failure while inserting financial_profile")

    monkeypatch.setattr(customer_repo, "create_financial_profile", _boom)

    with factory() as s:
        actor = s.scalar(select(Customer.id))
        assert actor is None
        # Load the admin user as actor
        from backend.app.models.entities import User

        admin = s.scalar(select(User).where(User.role == "admin"))
        assert admin is not None

        profile_in = FinancialProfileInput(
            income_total=Decimal("120000.00"),
            loan_amount=Decimal("360000.00"),
            loan_annuity=Decimal("18000.00"),
            income_type="Working",
            education_type="Higher education",
            housing_type="House / apartment",
            owns_realty=True,
            owns_car=False,
            occupation_type="Core staff",
            no_employment_date=False,
            employment_start_date=date(2024, 1, 1),
        )

        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            customer_service.create_customer_with_profile(
                s,
                actor=admin,
                customer_ref="ROLLBACK-1",
                full_name="Should Not Persist",
                profile_in=profile_in,
                ip_address="127.0.0.1",
            )

    # Verify ZERO customers and ZERO financial_profiles were persisted
    with factory() as s:
        assert s.scalar(select(func.count(Customer.id))) == 0
        assert s.scalar(select(func.count(FinancialProfile.id))) == 0
