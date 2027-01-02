"""Pydantic schemas for predictions, explanations, dashboard, settings, and audit logs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

DECISION_SUPPORT_NOTICE = (
    "Decision support only: this predicted probability of payment difficulties "
    "(Home Credit TARGET definition) informs human review and is not an automated lending decision."
)
EXPLANATION_NOTICE = (
    "Model contribution, not causation: SHAP values describe relative influence on the "
    "model's raw output score (not percentage-point changes in probability) and do not prove why a borrower may have payment difficulties."
)


class ThresholdsUsed(BaseModel):
    medium: Decimal
    high: Decimal


class ModelVersionSummary(BaseModel):
    id: int
    version_label: str
    target_definition: str


class PredictionSummaryItem(BaseModel):
    id: int
    customer_id: int
    probability: Decimal
    risk_category: Literal["low", "medium", "high"]
    model_version_id: int
    requested_by: int
    created_at: datetime


class PaginatedPredictionsResponse(BaseModel):
    items: list[PredictionSummaryItem]
    page: int
    page_size: int
    total: int


class PredictionDetailResponse(BaseModel):
    id: int
    customer_id: int
    probability: Decimal
    risk_category: Literal["low", "medium", "high"]
    thresholds_used: ThresholdsUsed
    model_version: ModelVersionSummary
    requested_by: int
    input_snapshot: dict[str, Any]
    created_at: datetime
    decision_support_notice: str = DECISION_SUPPORT_NOTICE


class ShapContributionItem(BaseModel):
    feature_name: str
    shap_value: float
    rank_by_impact: int
    direction: Literal["raises_risk", "lowers_risk", "neutral"]


class ExplanationResponse(BaseModel):
    prediction_id: int
    base_value: float
    unit: str
    contributions: list[ShapContributionItem]
    explanation_notice: str = EXPLANATION_NOTICE


class PredictionCreateResponse(BaseModel):
    prediction: PredictionDetailResponse
    explanation: ExplanationResponse
    decision_support_notice: str = DECISION_SUPPORT_NOTICE


# --- Dashboard schemas ---
class DashboardCustomersCount(BaseModel):
    total: int
    active: int


class DashboardPredictionsCount(BaseModel):
    total: int


class RiskDistributionCounts(BaseModel):
    low: int
    medium: int
    high: int


class FeatureShapMeanItem(BaseModel):
    feature_name: str
    mean_abs_shap: float


class DashboardPredictedSection(BaseModel):
    customers_assessed: int
    customers_not_assessed: int
    risk_distribution: RiskDistributionCounts
    predicted_high_risk_count: int
    mean_abs_shap_by_feature: list[FeatureShapMeanItem]


class DashboardObservedOutcomesSection(BaseModel):
    available: bool = False
    message: str = "No observed outcome data is loaded in the MVP."


class DashboardSummaryResponse(BaseModel):
    customers: DashboardCustomersCount
    predictions: DashboardPredictionsCount
    predicted: DashboardPredictedSection
    observed_outcomes: DashboardObservedOutcomesSection
    generated_at: datetime


# --- Settings & Audit Log schemas ---
class RiskThresholdsResponse(BaseModel):
    threshold_medium: float
    threshold_high: float
    is_placeholder: bool
    updated_at: datetime
    updated_by: int | None


class RiskThresholdsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    threshold_medium: float
    threshold_high: float

    @model_validator(mode="after")
    def check_ordering(self) -> RiskThresholdsUpdateRequest:
        if not (0.0 < self.threshold_medium < self.threshold_high < 1.0):
            raise ValueError(
                "Thresholds must satisfy 0 < threshold_medium < threshold_high < 1."
            )
        return self


class AuditLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    action: str
    entity_type: str
    entity_id: int | None
    details: dict[str, Any]
    ip_address: str | None
    attempted_email: str | None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogItem]
    page: int
    page_size: int
    total: int
