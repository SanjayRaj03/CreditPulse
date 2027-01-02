"""Main Dashboard summary endpoint (API_DESIGN.md).

Strictly separates `predicted` (model outputs on active customers' latest predictions)
from `observed_outcomes` (actual labelled outcomes, unavailable in MVP).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.database.session import get_db
from backend.app.models.entities import User
from backend.app.schemas.prediction import (
    DashboardCustomersCount,
    DashboardObservedOutcomesSection,
    DashboardPredictedSection,
    DashboardPredictionsCount,
    DashboardSummaryResponse,
    FeatureShapMeanItem,
    RiskDistributionCounts,
)
from backend.app.services import prediction_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    agg = prediction_service.get_dashboard_summary(db)
    return DashboardSummaryResponse(
        customers=DashboardCustomersCount(
            total=agg["customers_total"],
            active=agg["customers_active"],
        ),
        predictions=DashboardPredictionsCount(total=agg["predictions_total"]),
        predicted=DashboardPredictedSection(
            customers_assessed=agg["customers_assessed"],
            customers_not_assessed=agg["customers_not_assessed"],
            risk_distribution=RiskDistributionCounts(**agg["risk_distribution"]),
            predicted_high_risk_count=agg["predicted_high_risk_count"],
            mean_abs_shap_by_feature=[
                FeatureShapMeanItem(**item) for item in agg["mean_abs_shap_by_feature"]
            ],
        ),
        observed_outcomes=DashboardObservedOutcomesSection(),
        generated_at=datetime.now(timezone.utc),
    )
