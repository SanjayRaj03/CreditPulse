"""Risk assessment, stored explanation, dashboard, settings, and audit-log services."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.models.entities import (
    AuditLog,
    Customer,
    ModelVersion,
    Prediction,
    PredictionExplanation,
    SystemSetting,
    User,
)
from backend.app.repositories import audit_repo, customer_repo, prediction_repo
from backend.app.services.model_registry import ModelRegistry
from ml.features.builder import AppProfileInput, build_features_for_profile

RISK_THRESHOLDS_KEY = "risk_thresholds"


def _classify_risk(probability: float, threshold_medium: float, threshold_high: float) -> str:
    if probability < threshold_medium:
        return "low"
    if probability < threshold_high:
        return "medium"
    return "high"


def _get_validated_thresholds(db: Session) -> tuple[float, float, bool, SystemSetting]:
    setting = prediction_repo.get_setting(db, RISK_THRESHOLDS_KEY)
    if setting is None:
        raise AppError(
            503,
            "thresholds_not_configured",
            "Risk thresholds are not configured. Run the model registration script or contact an Admin.",
        )
    try:
        med = float(setting.value["threshold_medium"])
        hi = float(setting.value["threshold_high"])
        is_placeholder = bool(setting.value.get("is_placeholder", False))
    except (KeyError, TypeError, ValueError) as exc:
        raise AppError(503, "thresholds_invalid", "Stored risk thresholds are invalid.") from exc

    if not (0.0 < med < hi < 1.0):
        raise AppError(503, "thresholds_invalid", "Stored risk thresholds are out of range.")
    return med, hi, is_placeholder, setting


def _record_failed_prediction_audit(
    db: Session,
    *,
    actor: User,
    customer_id: int,
    reason: str,
    ip_address: str | None,
) -> None:
    """Write a separate audit entry for failed prediction attempts (approved design)."""
    try:
        audit_repo.create_audit_log(
            db,
            action="prediction_failed",
            entity_type="customer",
            user_id=actor.id,
            entity_id=customer_id,
            details={"reason": reason},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
    except Exception:
        db.rollback()


def create_prediction_for_customer(
    db: Session,
    *,
    actor: User,
    customer_id: int,
    model_registry: ModelRegistry,
    ip_address: str | None,
) -> tuple[Prediction, ModelVersion, list[PredictionExplanation]]:
    """Run end-to-end risk assessment and persist prediction + SHAP + audit in ONE transaction."""
    # Step 1: Load customer and financial profile in one consistent read
    customer = customer_repo.get_by_id(db, customer_id)
    if customer is None:
        raise AppError(404, "customer_not_found", "Customer not found.")
    if not customer.is_active:
        raise AppError(409, "customer_inactive", "Cannot assess a deactivated customer.")
    if customer.financial_profile is None:
        raise AppError(422, "profile_missing", "Customer has no financial profile to assess.")

    profile = customer.financial_profile

    # Step 2: Load active verified model and current thresholds
    try:
        model_row, predictor = model_registry.get_predictor_for_active_model(db)
    except (LookupError, RuntimeError) as exc:
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="model_unavailable", ip_address=ip_address
        )
        raise AppError(
            503,
            "model_unavailable",
            "No active verified model is available. Contact an Admin.",
        ) from exc

    try:
        threshold_medium, threshold_high, _, _ = _get_validated_thresholds(db)
    except AppError:
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="thresholds_unavailable", ip_address=ip_address
        )
        raise

    # Step 3: Build features using the shared ML feature module (UTC assessment date)
    assessment_date_utc = datetime.now(timezone.utc).date()
    app_input = AppProfileInput(
        income_total=float(profile.income_total),
        loan_amount=float(profile.loan_amount),
        loan_annuity=float(profile.loan_annuity),
        income_type=profile.income_type,
        education_type=profile.education_type,
        housing_type=profile.housing_type,
        owns_realty=profile.owns_realty,
        owns_car=profile.owns_car,
        occupation_type=profile.occupation_type,
        employment_start_date=profile.employment_start_date,
        no_employment_date=profile.no_employment_date,
    )
    try:
        features_df = build_features_for_profile(app_input, assessment_date_utc=assessment_date_utc)
    except ValueError as exc:
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="profile_validation_failed", ip_address=ip_address
        )
        raise AppError(422, "profile_cannot_be_scored", str(exc)) from exc

    # Step 4: Score + compute per-original-feature SHAP in-process
    try:
        ml_result = predictor.predict_single_with_explanation(features_df)
    except Exception as exc:
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="inference_error", ip_address=ip_address
        )
        raise AppError(500, "prediction_failed", "Failed to compute risk prediction.") from exc

    prob = ml_result.calibrated_probability
    if not (math.isfinite(prob) and 0.0 <= prob <= 1.0):
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="invalid_probability", ip_address=ip_address
        )
        raise AppError(500, "prediction_failed", "Model produced an invalid probability score.")

    risk_category = _classify_risk(prob, threshold_medium, threshold_high)

    # Step 5: Build immutable input_snapshot JSON
    row0 = features_df.iloc[0]
    emp_days_val = None if (row0["employment_days"] != row0["employment_days"]) else float(row0["employment_days"])
    input_snapshot: dict[str, Any] = {
        "snapshot_version": 1,
        "assessment_date_utc": assessment_date_utc.isoformat(),
        "entered_inputs": {
            "income_total": str(profile.income_total),
            "loan_amount": str(profile.loan_amount),
            "loan_annuity": str(profile.loan_annuity),
            "income_type": profile.income_type,
            "education_type": profile.education_type,
            "housing_type": profile.housing_type,
            "owns_realty": profile.owns_realty,
            "owns_car": profile.owns_car,
            "occupation_type": profile.occupation_type,
            "no_employment_date": profile.no_employment_date,
            "employment_start_date": (
                profile.employment_start_date.isoformat() if profile.employment_start_date else None
            ),
        },
        "calculated_features": {
            "employment_days": emp_days_val,
            "employment_days_missing": int(row0["employment_days_missing"]),
            "loan_to_income_ratio": round(float(row0["loan_to_income_ratio"]), 6),
            "payment_to_income_ratio": round(float(row0["payment_to_income_ratio"]), 6),
            "implied_loan_term": round(float(row0["implied_loan_term"]), 6),
        },
    }

    prob_dec = Decimal(str(prob)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    med_dec = Decimal(str(threshold_medium)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    hi_dec = Decimal(str(threshold_high)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    # Step 6: Persist prediction + 14 SHAP rows + audit entry in ONE atomic transaction
    try:
        pred_row = prediction_repo.create_prediction(
            db,
            customer_id=customer.id,
            model_version_id=model_row.id,
            requested_by=actor.id,
            probability=prob_dec,
            risk_category=risk_category,
            threshold_medium=med_dec,
            threshold_high=hi_dec,
            shap_base_value=ml_result.shap_base_value,
            input_snapshot=input_snapshot,
        )
        expl_rows = prediction_repo.create_explanations(
            db,
            prediction_id=pred_row.id,
            items=[
                (c.feature_name, c.shap_value, c.rank_by_impact)
                for c in ml_result.contributions
            ],
        )
        audit_repo.create_audit_log(
            db,
            action="prediction_created",
            entity_type="prediction",
            user_id=actor.id,
            entity_id=pred_row.id,
            details={
                "customer_id": customer.id,
                "model_version": model_row.version_label,
                "risk_category": risk_category,
            },
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
    except Exception:
        db.rollback()
        _record_failed_prediction_audit(
            db, actor=actor, customer_id=customer_id, reason="persistence_error", ip_address=ip_address
        )
        raise

    db.refresh(pred_row)
    return pred_row, model_row, expl_rows


def get_prediction_or_404(db: Session, prediction_id: int) -> Prediction:
    pred = prediction_repo.get_prediction_by_id(db, prediction_id)
    if pred is None:
        raise AppError(404, "prediction_not_found", "Prediction not found.")
    return pred


def list_customer_predictions(
    db: Session, *, customer_id: int, page: int, page_size: int
) -> tuple[list[Prediction], int]:
    if customer_repo.get_by_id(db, customer_id) is None:
        raise AppError(404, "customer_not_found", "Customer not found.")
    return prediction_repo.list_predictions_for_customer(
        db, customer_id=customer_id, page=page, page_size=page_size
    )


def get_dashboard_summary(db: Session) -> dict[str, Any]:
    return prediction_repo.get_dashboard_aggregates(db)


def get_risk_thresholds(db: Session) -> tuple[float, float, bool, SystemSetting]:
    return _get_validated_thresholds(db)


def update_risk_thresholds(
    db: Session,
    *,
    admin: User,
    threshold_medium: float,
    threshold_high: float,
    ip_address: str | None,
) -> SystemSetting:
    if not (0.0 < threshold_medium < threshold_high < 1.0):
        raise AppError(
            422,
            "validation_error",
            "Thresholds must satisfy 0 < threshold_medium < threshold_high < 1.",
        )

    setting = prediction_repo.get_setting(db, RISK_THRESHOLDS_KEY)
    old_values = dict(setting.value) if setting is not None else None
    new_values = {
        "threshold_medium": round(threshold_medium, 4),
        "threshold_high": round(threshold_high, 4),
        "is_placeholder": False,
    }

    if setting is None:
        setting = SystemSetting(
            key=RISK_THRESHOLDS_KEY,
            value=new_values,
            updated_by=admin.id,
        )
        db.add(setting)
    else:
        setting.value = new_values
        setting.updated_by = admin.id

    audit_repo.create_audit_log(
        db,
        action="risk_thresholds_updated",
        entity_type="system_setting",
        user_id=admin.id,
        entity_id=None,
        details={"old": old_values, "new": new_values},
        ip_address=ip_address,
        attempted_email=None,
    )
    db.commit()
    db.refresh(setting)
    return setting


def list_audit_logs(
    db: Session,
    *,
    user_id: int | None,
    action: str | None,
    from_dt: datetime | None,
    to_dt: datetime | None,
    page: int,
    page_size: int,
) -> tuple[list[AuditLog], int]:
    return prediction_repo.list_audit_logs_paginated(
        db,
        user_id=user_id,
        action=action,
        from_dt=from_dt,
        to_dt=to_dt,
        page=page,
        page_size=page_size,
    )
