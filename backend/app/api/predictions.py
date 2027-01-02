"""Prediction and stored SHAP explanation endpoints (API_DESIGN.md)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, pagination_params
from backend.app.database.session import get_db
from backend.app.models.entities import ModelVersion, Prediction, PredictionExplanation, User
from backend.app.schemas.prediction import (
    ExplanationResponse,
    ModelVersionSummary,
    PaginatedPredictionsResponse,
    PredictionCreateResponse,
    PredictionDetailResponse,
    PredictionSummaryItem,
    ShapContributionItem,
    ThresholdsUsed,
)
from backend.app.services import prediction_service
from backend.app.services.model_registry import ModelRegistry

router = APIRouter(tags=["predictions"])


def get_model_registry(request: Request) -> ModelRegistry:
    registry = getattr(request.app.state, "model_registry", None)
    if registry is None:
        registry = ModelRegistry()
        request.app.state.model_registry = registry
    return registry


def _build_prediction_detail(pred: Prediction, mv: ModelVersion) -> PredictionDetailResponse:
    return PredictionDetailResponse(
        id=pred.id,
        customer_id=pred.customer_id,
        probability=pred.probability,
        risk_category=pred.risk_category,  # type: ignore[arg-type]
        thresholds_used=ThresholdsUsed(medium=pred.threshold_medium, high=pred.threshold_high),
        model_version=ModelVersionSummary(
            id=mv.id,
            version_label=mv.version_label,
            target_definition=mv.target_definition,
        ),
        requested_by=pred.requested_by,
        input_snapshot=pred.input_snapshot,
        created_at=pred.created_at,
    )


def _build_explanation_response(
    pred: Prediction, mv: ModelVersion, explanations: list[PredictionExplanation]
) -> ExplanationResponse:
    ordered = sorted(explanations, key=lambda e: (e.rank_by_impact, e.feature_name))
    return ExplanationResponse(
        prediction_id=pred.id,
        base_value=pred.shap_base_value,
        unit=mv.shap_unit,
        contributions=[
            ShapContributionItem(
                feature_name=e.feature_name,
                shap_value=e.shap_value,
                rank_by_impact=e.rank_by_impact,
                direction=(
                    "raises_risk"
                    if e.shap_value > 0.0
                    else ("lowers_risk" if e.shap_value < 0.0 else "neutral")
                ),
            )
            for e in ordered
        ],
    )


@router.post(
    "/customers/{customer_id}/predictions",
    response_model=PredictionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_prediction(
    customer_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: ModelRegistry = Depends(get_model_registry),
) -> PredictionCreateResponse:
    """Assess an active customer using their stored financial profile (no request body)."""
    pred, mv, expl_rows = prediction_service.create_prediction_for_customer(
        db,
        actor=current_user,
        customer_id=customer_id,
        model_registry=registry,
        ip_address=get_client_ip(request),
    )
    return PredictionCreateResponse(
        prediction=_build_prediction_detail(pred, mv),
        explanation=_build_explanation_response(pred, mv, expl_rows),
    )


@router.get("/customers/{customer_id}/predictions", response_model=PaginatedPredictionsResponse)
def list_customer_predictions(
    customer_id: int,
    pagination: tuple[int, int] = Depends(pagination_params),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedPredictionsResponse:
    page, page_size = pagination
    items, total = prediction_service.list_customer_predictions(
        db, customer_id=customer_id, page=page, page_size=page_size
    )
    return PaginatedPredictionsResponse(
        items=[
            PredictionSummaryItem(
                id=p.id,
                customer_id=p.customer_id,
                probability=p.probability,
                risk_category=p.risk_category,  # type: ignore[arg-type]
                model_version_id=p.model_version_id,
                requested_by=p.requested_by,
                created_at=p.created_at,
            )
            for p in items
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/predictions/{prediction_id}", response_model=PredictionDetailResponse)
def get_prediction(
    prediction_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PredictionDetailResponse:
    pred = prediction_service.get_prediction_or_404(db, prediction_id)
    return _build_prediction_detail(pred, pred.model_version)


@router.get("/predictions/{prediction_id}/explanation", response_model=ExplanationResponse)
def get_prediction_explanation(
    prediction_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExplanationResponse:
    """Return stored SHAP explanation from prediction_explanations (never recomputed)."""
    pred = prediction_service.get_prediction_or_404(db, prediction_id)
    return _build_explanation_response(pred, pred.model_version, pred.explanations)
