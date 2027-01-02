"""Admin-only user management endpoints (API_DESIGN.md)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, pagination_params, require_roles
from backend.app.database.session import get_db
from backend.app.models.entities import User
from backend.app.schemas.user import (
    PaginatedUsersResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from backend.app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=PaginatedUsersResponse)
def list_users(
    pagination: tuple[int, int] = Depends(pagination_params),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> PaginatedUsersResponse:
    page, page_size = pagination
    items, total = user_service.list_users(db, page=page, page_size=page_size)
    return PaginatedUsersResponse(
        items=[UserResponse.model_validate(u) for u in items],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    request: Request,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserResponse:
    created = user_service.create_user(
        db,
        admin_user=admin,
        email=str(payload.email),
        full_name=payload.full_name,
        role=payload.role,
        password=payload.password,
        ip_address=get_client_ip(request),
    )
    return UserResponse.model_validate(created)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserResponse:
    user = user_service.get_user_or_404(db, user_id)
    return UserResponse.model_validate(user)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserResponse:
    updated = user_service.update_user(
        db,
        admin_user=admin,
        user_id=user_id,
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        ip_address=get_client_ip(request),
    )
    return UserResponse.model_validate(updated)
