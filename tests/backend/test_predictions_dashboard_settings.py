"""Integration tests for Phase 5 Batch 4: predictions, SHAP, dashboard, settings, and audit logs.

Runs against the separate PostgreSQL test database (`creditpulse_test`) using the real
verified `ml/artifacts/v1.0.0` bundle.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import create_db_engine, create_session_factory, get_db
from backend.app.main import create_app
from backend.app.models.entities import (
    AuditLog,
    ModelVersion,
    Prediction,
    PredictionExplanation,
)
from backend.app.repositories import prediction_repo
from ml.features.builder import MODEL_FEATURE_COLUMNS
from scripts.create_first_admin import create_first_admin
from scripts.register_model import register_and_activate_model

TEST_JWT_SECRET = "test_batch4_hs256_secret_key_with_at_least_32_bytes_54321"
ADMIN_PW = "AdminStrongPass123!"
ANALYST_PW = "AnalystStrongPass123!"
RELEASE_ARTIFACT_DIR = Path("ml/artifacts/v1.0.0")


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
    with factory() as s:
        create_first_admin(s, email="admin@example.com", full_name="Morgan Vance", password=ADMIN_PW)
        if (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file():
            register_and_activate_model(s, RELEASE_ARTIFACT_DIR)

    settings = Settings(
        app_env="development",
        jwt_secret_key=TEST_JWT_SECRET,
        access_token_expire_minutes=30,
    )
    app = create_app(settings, warmup_model=False)

    def _override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_customer(client: TestClient, token: str, ref: str, name: str, **prof_overrides) -> int:
    profile: dict[str, object] = {
        "income_total": "150000.00",
        "loan_amount": "540000.00",
        "loan_annuity": "27000.00",
        "income_type": "Working",
        "education_type": "Secondary / secondary special",
        "housing_type": "House / apartment",
        "owns_realty": True,
        "owns_car": False,
        "occupation_type": "Laborers",
        "no_employment_date": False,
        "employment_start_date": "2024-01-15",
    }
    profile.update(prof_overrides)
    resp = client.post(
        "/api/v1/customers",
        headers=_auth(token),
        json={"customer_ref": ref, "full_name": name, "financial_profile": profile},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0 not present",
)
def test_prediction_stored_explanation_snapshot_immutability_and_threshold_changes(ctx) -> None:
    client, factory, admin_tok, analyst_tok = ctx
    cust_id = _create_customer(client, analyst_tok, "PRED-001", "Jordan Blake")

    # 1. Create prediction (NO request body)
    p_resp = client.post(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok))
    assert p_resp.status_code == 201
    body = p_resp.json()
    pred = body["prediction"]
    expl = body["explanation"]

    pred_id = pred["id"]
    prob = float(pred["probability"])
    assert 0.0 <= prob <= 1.0
    assert pred["risk_category"] in ("low", "medium", "high")
    assert pred["thresholds_used"] == {"medium": "0.0800", "high": "0.1500"}
    assert pred["model_version"]["version_label"] == "v1.0.0"
    assert "payment difficulties" in pred["model_version"]["target_definition"]
    assert pred["input_snapshot"]["entered_inputs"]["income_total"] == "150000.00"
    assert "implied_loan_term" in pred["input_snapshot"]["calculated_features"]

    # Stored SHAP explanation matches 14 canonical features
    assert expl["unit"] == "log-odds (raw decision_function)"
    assert len(expl["contributions"]) == 14
    assert {c["feature_name"] for c in expl["contributions"]} == set(MODEL_FEATURE_COLUMNS)
    assert [c["rank_by_impact"] for c in expl["contributions"]] == list(range(1, 15))
    assert "not causation" in expl["explanation_notice"]

    # 2. Fetch stored explanation endpoint (reads from DB, never recomputed)
    expl_get = client.get(f"/api/v1/predictions/{pred_id}/explanation", headers=_auth(analyst_tok))
    assert expl_get.status_code == 200
    assert expl_get.json()["contributions"] == expl["contributions"]

    # 3. Edit customer profile AND change Admin risk thresholds -> old prediction stays IMMUTABLE
    put_prof = client.put(
        f"/api/v1/customers/{cust_id}/financial-profile",
        headers=_auth(analyst_tok),
        json={
            "income_total": "400000.00",
            "loan_amount": "540000.00",
            "loan_annuity": "27000.00",
            "income_type": "Working",
            "education_type": "Higher education",
            "housing_type": "House / apartment",
            "owns_realty": True,
            "owns_car": True,
            "occupation_type": "Managers",
            "no_employment_date": False,
            "employment_start_date": "2018-01-01",
        },
    )
    assert put_prof.status_code == 200

    # Credit Analyst cannot update thresholds -> 403
    assert (
        client.put(
            "/api/v1/settings/risk-thresholds",
            headers=_auth(analyst_tok),
            json={"threshold_medium": 0.01, "threshold_high": 0.02},
        ).status_code
        == 403
    )
    # Invalid ordering -> 422
    assert (
        client.put(
            "/api/v1/settings/risk-thresholds",
            headers=_auth(admin_tok),
            json={"threshold_medium": 0.20, "threshold_high": 0.15},
        ).status_code
        == 422
    )
    # Valid Admin threshold update -> applies to FUTURE predictions only
    thr_upd = client.put(
        "/api/v1/settings/risk-thresholds",
        headers=_auth(admin_tok),
        json={"threshold_medium": 0.01, "threshold_high": 0.02},
    )
    assert thr_upd.status_code == 200
    assert thr_upd.json()["is_placeholder"] is False

    # Re-fetch old prediction -> original snapshot & original thresholds 0.08/0.15 unchanged
    old_pred = client.get(f"/api/v1/predictions/{pred_id}", headers=_auth(analyst_tok)).json()
    assert old_pred["input_snapshot"]["entered_inputs"]["income_total"] == "150000.00"
    assert old_pred["thresholds_used"] == {"medium": "0.0800", "high": "0.1500"}

    # New prediction uses updated thresholds 0.01/0.02 and updated profile 400000.00
    p2 = client.post(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok)).json()["prediction"]
    assert p2["thresholds_used"] == {"medium": "0.0100", "high": "0.0200"}
    assert p2["input_snapshot"]["entered_inputs"]["income_total"] == "400000.00"
    assert p2["risk_category"] == "high"  # calibrated prob > 0.02

    # History returns newest first
    hist = client.get(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok))
    assert hist.status_code == 200
    assert hist.json()["total"] == 2
    assert [item["id"] for item in hist.json()["items"]] == [p2["id"], pred_id]


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0 not present",
)
def test_dashboard_separates_predicted_and_observed_and_filters_active_customers(ctx) -> None:
    client, _, admin_tok, analyst_tok = ctx

    # Empty dashboard: zero counts, never fabricated numbers
    empty = client.get("/api/v1/dashboard/summary", headers=_auth(analyst_tok)).json()
    assert empty["customers"] == {"total": 0, "active": 0}
    assert empty["predictions"] == {"total": 0}
    assert empty["predicted"]["customers_assessed"] == 0
    assert empty["predicted"]["mean_abs_shap_by_feature"] == []
    assert empty["observed_outcomes"]["available"] is False

    # Create 3 customers: c1 (active, assessed twice), c2 (active, unassessed), c3 (deactivated, assessed once)
    c1 = _create_customer(client, analyst_tok, "DB-1", "Active Assessed")
    _create_customer(client, analyst_tok, "DB-2", "Active Unassessed")
    c3 = _create_customer(client, analyst_tok, "DB-3", "Will Deactivate")

    assert client.post(f"/api/v1/customers/{c1}/predictions", headers=_auth(analyst_tok)).status_code == 201
    # Change thresholds so c1's second prediction is guaranteed "high"
    client.put(
        "/api/v1/settings/risk-thresholds",
        headers=_auth(admin_tok),
        json={"threshold_medium": 0.005, "threshold_high": 0.01},
    )
    assert client.post(f"/api/v1/customers/{c1}/predictions", headers=_auth(analyst_tok)).status_code == 201
    assert client.post(f"/api/v1/customers/{c3}/predictions", headers=_auth(analyst_tok)).status_code == 201

    # Deactivate c3
    assert client.post(f"/api/v1/customers/{c3}/deactivate", headers=_auth(admin_tok)).status_code == 200

    dash = client.get("/api/v1/dashboard/summary", headers=_auth(analyst_tok)).json()
    assert dash["customers"] == {"total": 3, "active": 2}
    # predictions.total counts ALL stored predictions (2 for c1 + 1 for deactivated c3 = 3)
    assert dash["predictions"] == {"total": 3}
    # predicted section uses ACTIVE customers' LATEST prediction only (1 assessed, 1 not assessed)
    assert dash["predicted"]["customers_assessed"] == 1
    assert dash["predicted"]["customers_not_assessed"] == 1
    assert dash["predicted"]["risk_distribution"] == {"low": 0, "medium": 0, "high": 1}
    assert dash["predicted"]["predicted_high_risk_count"] == 1
    assert len(dash["predicted"]["mean_abs_shap_by_feature"]) == 14
    # Observed outcomes strictly separate
    assert dash["observed_outcomes"]["available"] is False


def test_inactive_customer_missing_model_and_audit_log_rbac(ctx) -> None:
    client, factory, admin_tok, analyst_tok = ctx
    cust_id = _create_customer(client, analyst_tok, "ERR-1", "Inactive Test")

    # Deactivate customer -> 409 on prediction
    assert client.post(f"/api/v1/customers/{cust_id}/deactivate", headers=_auth(admin_tok)).status_code == 200
    r_inact = client.post(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok))
    assert r_inact.status_code == 409
    assert r_inact.json()["error"] == "customer_inactive"

    # Reactivate customer, then deactivate all model_versions -> 503 + prediction_failed audit row
    assert client.post(f"/api/v1/customers/{cust_id}/reactivate", headers=_auth(admin_tok)).status_code == 200
    with factory() as s:
        s.execute(update(ModelVersion).values(is_active=False))
        s.commit()

    r_nomodel = client.post(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok))
    assert r_nomodel.status_code == 503
    assert r_nomodel.json()["error"] == "model_unavailable"

    # Audit logs endpoint: Credit Analyst -> 403, Admin -> 200 with filter support
    assert client.get("/api/v1/audit-logs", headers=_auth(analyst_tok)).status_code == 403
    logs_resp = client.get("/api/v1/audit-logs?action=prediction_failed", headers=_auth(admin_tok))
    assert logs_resp.status_code == 200
    assert logs_resp.json()["total"] == 1
    assert logs_resp.json()["items"][0]["action"] == "prediction_failed"


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0 not present",
)
def test_prediction_transaction_rolls_back_cleanly_on_shap_save_failure(ctx, monkeypatch) -> None:
    client, factory, _, analyst_tok = ctx
    cust_id = _create_customer(client, analyst_tok, "RB-1", "Rollback Test")

    def _fail_explanations(*args, **kwargs):
        raise RuntimeError("Simulated DB error saving SHAP rows")

    monkeypatch.setattr(prediction_repo, "create_explanations", _fail_explanations)

    # TestClient with raise_server_exceptions=False returns 500 safe error envelope
    app = client.app
    safe_client = TestClient(app, raise_server_exceptions=False)
    resp = safe_client.post(f"/api/v1/customers/{cust_id}/predictions", headers=_auth(analyst_tok))
    assert resp.status_code == 500
    assert resp.json()["error"] == "internal_server_error"
    assert "request_id" in resp.json()

    # ZERO partial predictions or explanations persisted; separate prediction_failed audit row recorded
    with factory() as s:
        assert s.scalar(select(func.count(Prediction.id))) == 0
        assert s.scalar(select(func.count(PredictionExplanation.id))) == 0
        assert s.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "prediction_failed")) == 1


def test_zero_shap_value_returns_neutral_direction_and_updated_notice(ctx) -> None:
    """A stored SHAP value of 0.0 must return direction='neutral' (not 'raises_risk')."""
    from decimal import Decimal
    from backend.app.models.entities import User

    client, factory, _, analyst_tok = ctx
    cust_id = _create_customer(client, analyst_tok, "ZERO-SHAP", "Neutral Case")

    with factory() as s:
        mv = s.scalar(select(ModelVersion).where(ModelVersion.is_active.is_(True)))
        user = s.scalar(select(User).where(User.email == "analyst@example.com"))
        assert mv is not None and user is not None

        pred = Prediction(
            customer_id=cust_id,
            model_version_id=mv.id,
            requested_by=user.id,
            probability=Decimal("0.090000"),
            risk_category="medium",
            threshold_medium=Decimal("0.0800"),
            threshold_high=Decimal("0.1500"),
            shap_base_value=-2.5,
            input_snapshot={"snapshot_version": 1},
        )
        s.add(pred)
        s.flush()
        s.add_all(
            [
                PredictionExplanation(prediction_id=pred.id, feature_name="income_total", shap_value=0.15, rank_by_impact=1),
                PredictionExplanation(prediction_id=pred.id, feature_name="employment_days", shap_value=-0.10, rank_by_impact=2),
                PredictionExplanation(prediction_id=pred.id, feature_name="owns_realty", shap_value=0.0, rank_by_impact=3),
            ]
        )
        s.commit()
        pred_id = pred.id

    resp = client.get(f"/api/v1/predictions/{pred_id}/explanation", headers=_auth(analyst_tok))
    assert resp.status_code == 200
    body = resp.json()

    by_feat = {c["feature_name"]: c["direction"] for c in body["contributions"]}
    assert by_feat["income_total"] == "raises_risk"
    assert by_feat["employment_days"] == "lowers_risk"
    assert by_feat["owns_realty"] == "neutral"

    assert "why a borrower may have payment difficulties" in body["explanation_notice"]
    assert "why a borrower will default" not in body["explanation_notice"]
