"""Repository for predictions, stored SHAP explanations, model versions, settings, and dashboard aggregates."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.app.models.entities import (
    AuditLog,
    Customer,
    ModelVersion,
    Prediction,
    PredictionExplanation,
    SystemSetting,
)


def get_active_model_version(db: Session) -> ModelVersion | None:
    return db.scalar(select(ModelVersion).where(ModelVersion.is_active.is_(True)))


def get_setting(db: Session, key: str) -> SystemSetting | None:
    return db.get(SystemSetting, key)


def create_prediction(
    db: Session,
    *,
    customer_id: int,
    model_version_id: int,
    requested_by: int,
    probability: Decimal,
    risk_category: str,
    threshold_medium: Decimal,
    threshold_high: Decimal,
    shap_base_value: float,
    input_snapshot: dict[str, Any],
) -> Prediction:
    pred = Prediction(
        customer_id=customer_id,
        model_version_id=model_version_id,
        requested_by=requested_by,
        probability=probability,
        risk_category=risk_category,
        threshold_medium=threshold_medium,
        threshold_high=threshold_high,
        shap_base_value=shap_base_value,
        input_snapshot=input_snapshot,
    )
    db.add(pred)
    db.flush()
    return pred


def create_explanations(
    db: Session,
    *,
    prediction_id: int,
    items: list[tuple[str, float, int]],
) -> list[PredictionExplanation]:
    rows = [
        PredictionExplanation(
            prediction_id=prediction_id,
            feature_name=feature_name,
            shap_value=shap_value,
            rank_by_impact=rank,
        )
        for feature_name, shap_value, rank in items
    ]
    db.add_all(rows)
    db.flush()
    return rows


def get_prediction_by_id(db: Session, prediction_id: int) -> Prediction | None:
    stmt = (
        select(Prediction)
        .options(joinedload(Prediction.model_version), joinedload(Prediction.explanations))
        .where(Prediction.id == prediction_id)
    )
    return db.scalar(stmt)


def list_predictions_for_customer(
    db: Session,
    *,
    customer_id: int,
    page: int,
    page_size: int,
) -> tuple[list[Prediction], int]:
    total = int(
        db.scalar(select(func.count(Prediction.id)).where(Prediction.customer_id == customer_id)) or 0
    )
    offset = (page - 1) * page_size
    stmt = (
        select(Prediction)
        .where(Prediction.customer_id == customer_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    return list(db.scalars(stmt).all()), total


def list_audit_logs_paginated(
    db: Session,
    *,
    user_id: int | None,
    action: str | None,
    from_dt: datetime | None,
    to_dt: datetime | None,
    page: int,
    page_size: int,
) -> tuple[list[AuditLog], int]:
    filters = []
    if user_id is not None:
        filters.append(AuditLog.user_id == user_id)
    if action:
        filters.append(AuditLog.action == action.strip())
    if from_dt is not None:
        filters.append(AuditLog.created_at >= from_dt)
    if to_dt is not None:
        filters.append(AuditLog.created_at <= to_dt)

    total = int(db.scalar(select(func.count(AuditLog.id)).where(*filters)) or 0)
    offset = (page - 1) * page_size
    stmt = (
        select(AuditLog)
        .where(*filters)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    return list(db.scalars(stmt).all()), total


def get_dashboard_aggregates(db: Session) -> dict[str, Any]:
    """Compute dashboard aggregates strictly from stored PostgreSQL rows.

    - `customers_total`: all customers; `customers_active`: active customers only.
    - `predictions_total`: ALL stored predictions (including deactivated customers).
    - `risk_distribution`, `customers_assessed`, `customers_not_assessed`, and
      `predicted_high_risk_count`: latest prediction per ACTIVE customer only.
    - `mean_abs_shap`: average |shap_value| across latest predictions of ACTIVE
      customers made by the ACTIVE model version.
    """
    customers_total = int(db.scalar(select(func.count(Customer.id))) or 0)
    customers_active = int(
        db.scalar(select(func.count(Customer.id)).where(Customer.is_active.is_(True))) or 0
    )
    predictions_total = int(db.scalar(select(func.count(Prediction.id))) or 0)

    # Latest prediction per ACTIVE customer using PostgreSQL DISTINCT ON / window row_number()
    ranked_sq = (
        select(
            Prediction.id.label("prediction_id"),
            Prediction.customer_id.label("customer_id"),
            Prediction.risk_category.label("risk_category"),
            Prediction.model_version_id.label("model_version_id"),
            func.row_number()
            .over(
                partition_by=Prediction.customer_id,
                order_by=(Prediction.created_at.desc(), Prediction.id.desc()),
            )
            .label("rn"),
        )
        .join(Customer, Customer.id == Prediction.customer_id)
        .where(Customer.is_active.is_(True))
        .subquery()
    )

    latest_active_sq = select(ranked_sq).where(ranked_sq.c.rn == 1).subquery()

    dist_rows = db.execute(
        select(latest_active_sq.c.risk_category, func.count()).group_by(
            latest_active_sq.c.risk_category
        )
    ).all()
    dist = {"low": 0, "medium": 0, "high": 0}
    for cat, cnt in dist_rows:
        if cat in dist:
            dist[cat] = int(cnt)

    customers_assessed = dist["low"] + dist["medium"] + dist["high"]
    customers_not_assessed = max(0, customers_active - customers_assessed)

    # Mean |SHAP| per feature for active customers' latest predictions made by the active model
    active_model = get_active_model_version(db)
    mean_abs_shap: list[dict[str, Any]] = []
    if active_model is not None and customers_assessed > 0:
        shap_rows = db.execute(
            select(
                PredictionExplanation.feature_name,
                func.avg(func.abs(PredictionExplanation.shap_value)).label("mean_abs"),
            )
            .join(latest_active_sq, latest_active_sq.c.prediction_id == PredictionExplanation.prediction_id)
            .where(latest_active_sq.c.model_version_id == active_model.id)
            .group_by(PredictionExplanation.feature_name)
            .order_by(func.avg(func.abs(PredictionExplanation.shap_value)).desc())
        ).all()
        mean_abs_shap = [
            {"feature_name": str(feat), "mean_abs_shap": round(float(val), 6)}
            for feat, val in shap_rows
        ]

    return {
        "customers_total": customers_total,
        "customers_active": customers_active,
        "predictions_total": predictions_total,
        "customers_assessed": customers_assessed,
        "customers_not_assessed": customers_not_assessed,
        "risk_distribution": dist,
        "predicted_high_risk_count": dist["high"],
        "mean_abs_shap_by_feature": mean_abs_shap,
    }
