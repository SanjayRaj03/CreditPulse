"""Public health check endpoint (GET /api/v1/health).

Returns non-sensitive service, database, and active-model status for container and
local development health checks (see API_DESIGN.md).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.models.entities import ModelVersion

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    database: str
    active_model_version: str | None
    model_loaded: bool
    timestamp_utc: str


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request, db: Session = Depends(get_db)) -> HealthResponse:
    """Report API, database connectivity, and active model status (no sensitive data)."""
    db_status = "ok"
    active_version: str | None = None
    try:
        db.execute(text("SELECT 1"))
        active_version = db.scalar(
            select(ModelVersion.version_label).where(ModelVersion.is_active.is_(True))
        )
    except Exception:
        db_status = "unavailable"

    registry = getattr(request.app.state, "model_registry", None)
    model_loaded = bool(registry.is_loaded) if registry is not None else False
    overall = "ok" if db_status == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        database=db_status,
        active_model_version=active_version,
        model_loaded=model_loaded,
        timestamp_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
