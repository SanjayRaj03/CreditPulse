"""Risk-threshold settings and Admin audit-log endpoints (API_DESIGN.md)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, pagination_params, require_roles
from backend.app.database.session import get_db
from backend.app.models.entities import User
from backend.app.schemas.prediction import (
    AuditLogItem,
    PaginatedAuditLogsResponse,
    RiskThresholdsResponse,
    RiskThresholdsUpdateRequest,
)
from backend.app.services import prediction_service

router = APIRouter(tags=["settings-and-audit"])


@router.get("/settings/risk-thresholds", response_model=RiskThresholdsResponse)
def get_risk_thresholds(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskThresholdsResponse:
    med, hi, is_placeholder, setting = prediction_service.get_risk_thresholds(db)
    return RiskThresholdsResponse(
        threshold_medium=med,
        threshold_high=hi,
        is_placeholder=is_placeholder,
        updated_at=setting.updated_at,
        updated_by=setting.updated_by,
    )


@router.put("/settings/risk-thresholds", response_model=RiskThresholdsResponse)
def update_risk_thresholds(
    payload: RiskThresholdsUpdateRequest,
    request: Request,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> RiskThresholdsResponse:
    setting = prediction_service.update_risk_thresholds(
        db,
        admin=admin,
        threshold_medium=payload.threshold_medium,
        threshold_high=payload.threshold_high,
        ip_address=get_client_ip(request),
    )
    return RiskThresholdsResponse(
        threshold_medium=float(setting.value["threshold_medium"]),
        threshold_high=float(setting.value["threshold_high"]),
        is_placeholder=bool(setting.value.get("is_placeholder", False)),
        updated_at=setting.updated_at,
        updated_by=setting.updated_by,
    )


@router.get("/audit-logs", response_model=PaginatedAuditLogsResponse)
def list_audit_logs(
    user_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None, max_length=64),
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
    pagination: tuple[int, int] = Depends(pagination_params),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogsResponse:
    page, page_size = pagination
    items, total = prediction_service.list_audit_logs(
        db,
        user_id=user_id,
        action=action,
        from_dt=from_dt,
        to_dt=to_dt,
        page=page,
        page_size=page_size,
    )
    return PaginatedAuditLogsResponse(
        items=[AuditLogItem.model_validate(row) for row in items],
        page=page,
        page_size=page_size,
        total=total,
    )
