"""Shared FastAPI dependencies: JWT verification, per-request user reload, RBAC + 403 audit."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.core.errors import AppError
from backend.app.core.security import decode_access_token
from backend.app.database.session import get_db
from backend.app.models.entities import User
from backend.app.repositories import audit_repo, user_repo

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Return Settings attached to app.state (falls back to global cached settings)."""
    return getattr(request.app.state, "settings", None) or get_settings()


def get_client_ip(request: Request) -> str | None:
    """Return the client IP address (Phase 8 will restrict X-Forwarded-For to Caddy only)."""
    if request.client is not None:
        return request.client.host
    return None


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Verify Bearer HS256 JWT and reload the user from PostgreSQL on EVERY request.

    Reloading ensures role changes and account deactivations take effect immediately.
    """
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(401, "not_authenticated", "Authentication required.")

    try:
        user_id = decode_access_token(
            credentials.credentials,
            secret_key=settings.jwt_secret_key,
        )
    except ValueError:
        raise AppError(401, "invalid_token", "Invalid or expired authentication token.")

    user = user_repo.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise AppError(401, "not_authenticated", "Authentication required.")

    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Enforce server-side RBAC and write a 403 audit log row on denial."""

    def _checker(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if current_user.role not in allowed_roles:
            audit_repo.create_audit_log(
                db,
                action="access_denied",
                entity_type="endpoint",
                user_id=current_user.id,
                entity_id=None,
                details={
                    "method": request.method,
                    "path": request.url.path,
                    "required_roles": list(allowed_roles),
                    "actual_role": current_user.role,
                },
                ip_address=get_client_ip(request),
                attempted_email=None,
            )
            db.commit()
            raise AppError(403, "forbidden", "You do not have permission to perform this action.")
        return current_user

    return _checker


def pagination_params(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> tuple[int, int]:
    """Standard MVP pagination parameters (default 20, max 100)."""
    return page, page_size
