"""PostgreSQL constraint, migration, model-registration, and /health tests.

Runs against a SEPARATE test PostgreSQL database (`TEST_DATABASE_URL` from `.env`),
never touching the development database.
"""

from __future__ import annotations

import os
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import create_db_engine, create_session_factory, get_db
from backend.app.main import create_app
from backend.app.models.entities import (
    AuditLog,
    Customer,
    FinancialProfile,
    ModelVersion,
    Prediction,
    PredictionExplanation,
    SystemSetting,
    User,
)
from scripts.register_model import RISK_THRESHOLDS_KEY, register_and_activate_model

RELEASE_ARTIFACT_DIR = Path("ml/artifacts/v1.0.0")


@pytest.fixture(scope="module")
def test_db_url() -> str:
    url = get_settings().test_database_url
    if "creditpulse_test" not in url:
        pytest.fail(f"Refusing to run DB tests against non-test database URL: {url}")
    return url


@pytest.fixture(scope="module")
def migrated_engine(test_db_url: str):
    engine = create_db_engine(test_db_url)
    # Verify PostgreSQL test database is reachable before running migrations
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    # Apply Alembic migrations cleanly from scratch on the test database
    prev = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = test_db_url
    try:
        alembic_cfg = Config("alembic.ini")
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")
    finally:
        if prev is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = prev

    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(migrated_engine):
    """Provide a clean test DB session with all tables truncated before each test."""
    with migrated_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_logs, system_settings, prediction_explanations, "
                "predictions, model_versions, financial_profiles, customers, users "
                "RESTART IDENTITY CASCADE"
            )
        )
    factory = create_session_factory(migrated_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


def _create_user(session: Session, email: str = "analyst@example.com", role: str = "credit_analyst") -> User:
    user = User(
        email=email,
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash_for_schema_test",
        full_name="Alex Rivera",
        role=role,
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def _create_customer(session: Session, creator: User, ref: str = "CUST-0001") -> Customer:
    cust = Customer(
        customer_ref=ref,
        full_name="Jordan Taylor",
        is_active=True,
        created_by=creator.id,
    )
    session.add(cust)
    session.flush()
    return cust


def _valid_profile_kwargs(customer_id: int) -> dict[str, object]:
    return {
        "customer_id": customer_id,
        "income_total": Decimal("180000.00"),
        "loan_amount": Decimal("540000.00"),
        "loan_annuity": Decimal("27000.00"),
        "income_type": "Working",
        "education_type": "Higher education",
        "housing_type": "House / apartment",
        "owns_realty": True,
        "owns_car": False,
        "occupation_type": "Accountants",
        "no_employment_date": False,
        "employment_start_date": date(2023, 5, 1),
    }


def test_alembic_migration_creates_all_eight_tables(migrated_engine) -> None:
    tables = set(inspect(migrated_engine).get_table_names())
    expected = {
        "users",
        "customers",
        "financial_profiles",
        "model_versions",
        "predictions",
        "prediction_explanations",
        "system_settings",
        "audit_logs",
        "alembic_version",
    }
    assert expected.issubset(tables)


def test_users_case_insensitive_unique_email_and_role_check(db_session: Session) -> None:
    _create_user(db_session, email="Admin@Example.com", role="admin")
    db_session.commit()

    # Duplicate email with different case must fail
    db_session.add(
        User(
            email="admin@example.com",
            password_hash="$argon2id$fake",
            full_name="Duplicate",
            role="credit_analyst",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Invalid role must fail CHECK constraint
    db_session.add(
        User(
            email="other@example.com",
            password_hash="$argon2id$fake",
            full_name="Bad Role",
            role="superadmin",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_financial_profile_constraints_amounts_categories_and_employment_xor(db_session: Session) -> None:
    user = _create_user(db_session)
    cust1 = _create_customer(db_session, user, "CUST-1001")
    cust2 = _create_customer(db_session, user, "CUST-1002")
    db_session.commit()

    # Valid profile with employment date
    p1 = FinancialProfile(**_valid_profile_kwargs(cust1.id))
    db_session.add(p1)
    # Valid profile with no_employment_date=True and null occupation_type (e.g., Pensioner)
    p2_kw = _valid_profile_kwargs(cust2.id)
    p2_kw.update(
        {
            "income_type": "Pensioner",
            "occupation_type": None,
            "no_employment_date": True,
            "employment_start_date": None,
        }
    )
    db_session.add(FinancialProfile(**p2_kw))
    db_session.commit()

    # Test invalid cases on a third customer
    cust3 = _create_customer(db_session, user, "CUST-1003")
    db_session.commit()

    invalid_mutations = [
        {"income_total": Decimal("0.00")},
        {"loan_amount": Decimal("-100.00")},
        {"loan_annuity": Decimal("0.00")},
        {"income_type": "Businessman"},  # excluded from cash-loan subset
        {"education_type": "PhD"},
        {"housing_type": "Castle"},
        {"occupation_type": "Astronaut"},
        # Employment XOR violation: BOTH set
        {"no_employment_date": True, "employment_start_date": date(2024, 1, 1)},
        # Employment XOR violation: NEITHER set
        {"no_employment_date": False, "employment_start_date": None},
    ]
    for bad in invalid_mutations:
        kw = _valid_profile_kwargs(cust3.id)
        kw.update(bad)
        db_session.add(FinancialProfile(**kw))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


def test_model_versions_single_active_partial_unique_index(db_session: Session) -> None:
    def _mv(label: str, active: bool) -> ModelVersion:
        return ModelVersion(
            version_label=label,
            artifact_path=f"ml/artifacts/{label}/model_bundle.joblib",
            artifact_sha256="a" * 64,
            feature_list=["income_total"],
            target_definition="Home Credit TARGET",
            training_population="Cash loans",
            shap_unit="log-odds (raw decision_function)",
            is_active=active,
        )

    db_session.add(_mv("v0.1.0", False))
    db_session.add(_mv("v0.2.0", False))
    db_session.add(_mv("v1.0.0", True))
    db_session.commit()

    # Second active model must violate partial unique index
    db_session.add(_mv("v1.1.0", True))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_predictions_and_explanations_constraints_and_restrict_fks(db_session: Session) -> None:
    user = _create_user(db_session)
    cust = _create_customer(db_session, user, "CUST-2001")
    mv = ModelVersion(
        version_label="v1.0.0",
        artifact_path="ml/artifacts/v1.0.0/model_bundle.joblib",
        artifact_sha256="b" * 64,
        feature_list=["income_total"],
        target_definition="Home Credit TARGET",
        training_population="Cash loans",
        shap_unit="log-odds (raw decision_function)",
        is_active=True,
    )
    db_session.add(mv)
    db_session.commit()

    # Invalid thresholds: medium >= high
    db_session.add(
        Prediction(
            customer_id=cust.id,
            model_version_id=mv.id,
            requested_by=user.id,
            probability=Decimal("0.120000"),
            risk_category="medium",
            threshold_medium=Decimal("0.1500"),
            threshold_high=Decimal("0.1500"),
            shap_base_value=-2.5,
            input_snapshot={"v": 1},
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Invalid probability > 1
    db_session.add(
        Prediction(
            customer_id=cust.id,
            model_version_id=mv.id,
            requested_by=user.id,
            probability=Decimal("1.050000"),
            risk_category="high",
            threshold_medium=Decimal("0.0800"),
            threshold_high=Decimal("0.1500"),
            shap_base_value=-2.5,
            input_snapshot={"v": 1},
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Valid prediction + explanation
    pred = Prediction(
        customer_id=cust.id,
        model_version_id=mv.id,
        requested_by=user.id,
        probability=Decimal("0.112500"),
        risk_category="medium",
        threshold_medium=Decimal("0.0800"),
        threshold_high=Decimal("0.1500"),
        shap_base_value=-2.57,
        input_snapshot={"assessment_date": "2027-01-02"},
    )
    db_session.add(pred)
    db_session.flush()

    db_session.add(
        PredictionExplanation(
            prediction_id=pred.id,
            feature_name="implied_loan_term",
            shap_value=0.31,
            rank_by_impact=1,
        )
    )
    db_session.commit()

    # Duplicate (prediction_id, feature_name) must fail
    db_session.add(
        PredictionExplanation(
            prediction_id=pred.id,
            feature_name="implied_loan_term",
            shap_value=-0.10,
            rank_by_impact=2,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # RESTRICT FK: deleting a customer with predictions must fail
    db_session.delete(cust)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0 not present",
)
def test_register_model_script_and_health_endpoint(
    db_session: Session, migrated_engine, tmp_path: Path
) -> None:
    # 1. Register v1.0.0 from ml/artifacts/v1.0.0
    model_row, thresholds = register_and_activate_model(db_session, RELEASE_ARTIFACT_DIR)
    assert model_row.version_label == "v1.0.0"
    assert model_row.is_active is True
    assert thresholds["threshold_medium"] == 0.08
    assert thresholds["threshold_high"] == 0.15
    assert thresholds["is_placeholder"] is False

    # Verify audit entry written
    audit = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "model_activated")
    )
    assert audit is not None
    assert audit.user_id is None
    assert audit.details["version_label"] == "v1.0.0"

    # 2. If Admin sets custom non-placeholder thresholds, re-registering preserves them
    setting = db_session.get(SystemSetting, RISK_THRESHOLDS_KEY)
    assert setting is not None
    setting.value = {"threshold_medium": 0.09, "threshold_high": 0.18, "is_placeholder": False}
    db_session.commit()

    _, preserved = register_and_activate_model(db_session, RELEASE_ARTIFACT_DIR)
    assert preserved["threshold_medium"] == 0.09
    assert preserved["threshold_high"] == 0.18

    # 3. Tampered artifact must be rejected
    tampered_dir = tmp_path / "v1.0.0"
    shutil.copytree(RELEASE_ARTIFACT_DIR, tampered_dir)
    with (tampered_dir / "model_bundle.joblib").open("ab") as fh:
        fh.write(b"\x01")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        register_and_activate_model(db_session, tampered_dir)

    # 4. GET /api/v1/health reports ok + active model v1.0.0
    factory = create_session_factory(migrated_engine)
    app = create_app(Settings(app_env="development"))

    def _override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["active_model_version"] == "v1.0.0"
    assert body["timestamp_utc"].endswith("Z")

    # 5. In production mode, automatic API docs are disabled
    prod_app = create_app(Settings(app_env="production"))
    prod_client = TestClient(prod_app)
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404
