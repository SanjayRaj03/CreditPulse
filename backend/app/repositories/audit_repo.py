"""Repository for append-only audit logs and failed-attempt rate-limit queries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.entities import AuditLog

RATE_LIMITED_FAILURE_ACTIONS: tuple[str, ...] = ("login_failed", "change_password_failed")


def create_audit_log(
    db: Session,
    *,
    action: str,
    entity_type: str,
    user_id: int | None = None,
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    attempted_email: str | None = None,
) -> AuditLog:
    row = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip_address=ip_address,
        attempted_email=attempted_email.strip().lower()[:255] if attempted_email else None,
    )
    db.add(row)
    db.flush()
    return row


def count_recent_failures_by_email(
    db: Session,
    *,
    email_lower: str,
    since_utc: datetime,
) -> tuple[int, datetime | None]:
    """Count recent login/change-password failures for an email and return oldest timestamp."""
    stmt = select(func.count(AuditLog.id), func.min(AuditLog.created_at)).where(
        AuditLog.action.in_(RATE_LIMITED_FAILURE_ACTIONS),
        AuditLog.attempted_email == email_lower,
        AuditLog.created_at >= since_utc,
    )
    cnt, oldest = db.execute(stmt).one()
    return int(cnt or 0), oldest


def count_recent_failures_by_ip(
    db: Session,
    *,
    ip_address: str,
    since_utc: datetime,
) -> tuple[int, datetime | None]:
    """Count recent login/change-password failures from an IP and return oldest timestamp."""
    stmt = select(func.count(AuditLog.id), func.min(AuditLog.created_at)).where(
        AuditLog.action.in_(RATE_LIMITED_FAILURE_ACTIONS),
        AuditLog.ip_address == ip_address,
        AuditLog.created_at >= since_utc,
    )
    cnt, oldest = db.execute(stmt).one()
    return int(cnt or 0), oldest
