"""Authentication business logic: login, rate limiting, logout, and change-password.

Implements API_DESIGN.md and SECURITY_AND_DATA_FLOW.md:
- 5 failed attempts per email and 20 per IP in a 15-minute sliding window -> 429 + Retry-After.
- Refused (429) attempts are NOT added to the failure count.
- Identical 401 and 429 responses for known and unknown emails (unknown emails counted too).
- Wrong current_password on change-password counts towards the same per-email and per-IP limits.
- Access tokens expire in 30 minutes (HS256, no refresh); logout writes an audit entry only.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.errors import AppError
from backend.app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    verify_password,
)
from backend.app.models.entities import User
from backend.app.repositories import audit_repo, user_repo

RATE_LIMIT_WINDOW_MINUTES = 15
MAX_FAILURES_PER_EMAIL = 5
MAX_FAILURES_PER_IP = 20


def _compute_retry_after_seconds(now_utc: datetime, oldest_failure: datetime | None) -> int:
    if oldest_failure is None:
        return RATE_LIMIT_WINDOW_MINUTES * 60
    if oldest_failure.tzinfo is None:
        oldest_failure = oldest_failure.replace(tzinfo=timezone.utc)
    window_end = oldest_failure + timedelta(minutes=RATE_LIMIT_WINDOW_MINUTES)
    remaining = (window_end - now_utc).total_seconds()
    return max(1, int(math.ceil(remaining)))


def _enforce_rate_limits(
    db: Session,
    *,
    email_lower: str,
    ip_address: str | None,
    now_utc: datetime,
) -> None:
    since_utc = now_utc - timedelta(minutes=RATE_LIMIT_WINDOW_MINUTES)

    email_count, email_oldest = audit_repo.count_recent_failures_by_email(
        db, email_lower=email_lower, since_utc=since_utc
    )
    if email_count >= MAX_FAILURES_PER_EMAIL:
        retry_after = _compute_retry_after_seconds(now_utc, email_oldest)
        raise AppError(
            429,
            "too_many_attempts",
            "Too many failed attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    if ip_address:
        ip_count, ip_oldest = audit_repo.count_recent_failures_by_ip(
            db, ip_address=ip_address, since_utc=since_utc
        )
        if ip_count >= MAX_FAILURES_PER_IP:
            retry_after = _compute_retry_after_seconds(now_utc, ip_oldest)
            raise AppError(
                429,
                "too_many_attempts",
                "Too many failed attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )


def login_user(
    db: Session,
    *,
    email: str,
    password: str,
    ip_address: str | None,
    settings: Settings,
) -> tuple[str, int, User]:
    """Authenticate a user, enforcing per-email and per-IP rate limits."""
    now_utc = datetime.now(timezone.utc)
    email_lower = email.strip().lower()[:255]

    _enforce_rate_limits(db, email_lower=email_lower, ip_address=ip_address, now_utc=now_utc)

    user = user_repo.get_by_email_ci(db, email_lower)

    if user is None:
        # Constant-work timing guard against account enumeration
        verify_password(DUMMY_PASSWORD_HASH, password)
        password_ok = False
    else:
        password_ok = verify_password(user.password_hash, password)

    if user is None or not user.is_active or not password_ok:
        audit_repo.create_audit_log(
            db,
            action="login_failed",
            entity_type="auth",
            user_id=None,
            entity_id=None,
            details={"reason": "invalid_credentials"},
            ip_address=ip_address,
            attempted_email=email_lower,
        )
        db.commit()
        raise AppError(401, "invalid_credentials", "Invalid email or password.")

    user.last_login_at = now_utc
    audit_repo.create_audit_log(
        db,
        action="login_success",
        entity_type="user",
        user_id=user.id,
        entity_id=user.id,
        details={},
        ip_address=ip_address,
        attempted_email=None,
    )
    db.commit()
    db.refresh(user)

    token, expires_in = create_access_token(
        user.id,
        secret_key=settings.jwt_secret_key,
        expires_minutes=settings.access_token_expire_minutes,
    )
    return token, expires_in, user


def logout_user(
    db: Session,
    *,
    current_user: User,
    ip_address: str | None,
) -> None:
    """Record a logout audit event (stateless token expires naturally after 30 minutes)."""
    audit_repo.create_audit_log(
        db,
        action="logout",
        entity_type="user",
        user_id=current_user.id,
        entity_id=current_user.id,
        details={},
        ip_address=ip_address,
        attempted_email=None,
    )
    db.commit()


def change_password(
    db: Session,
    *,
    current_user: User,
    current_password: str,
    new_password: str,
    ip_address: str | None,
) -> None:
    """Change the logged-in user's password; wrong current passwords count toward email/IP limits."""
    now_utc = datetime.now(timezone.utc)
    email_lower = current_user.email.strip().lower()[:255]

    _enforce_rate_limits(db, email_lower=email_lower, ip_address=ip_address, now_utc=now_utc)

    if not verify_password(current_user.password_hash, current_password):
        audit_repo.create_audit_log(
            db,
            action="change_password_failed",
            entity_type="user",
            user_id=current_user.id,
            entity_id=current_user.id,
            details={"reason": "invalid_current_password"},
            ip_address=ip_address,
            attempted_email=email_lower,
        )
        db.commit()
        raise AppError(400, "invalid_current_password", "Current password is incorrect.")

    if new_password == current_password:
        raise AppError(
            422,
            "validation_error",
            "New password must be different from the current password.",
            details=[{"field": "new_password", "message": "Must differ from current_password"}],
        )

    current_user.password_hash = hash_password(new_password)
    audit_repo.create_audit_log(
        db,
        action="password_changed",
        entity_type="user",
        user_id=current_user.id,
        entity_id=current_user.id,
        details={},
        ip_address=ip_address,
        attempted_email=None,
    )
    db.commit()
