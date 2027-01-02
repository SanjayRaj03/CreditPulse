"""Admin user management business logic (API_DESIGN.md)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.core.security import hash_password
from backend.app.models.entities import User
from backend.app.repositories import audit_repo, user_repo


def list_users(db: Session, *, page: int, page_size: int) -> tuple[list[User], int]:
    return user_repo.list_paginated(db, page=page, page_size=page_size)


def get_user_or_404(db: Session, user_id: int) -> User:
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise AppError(404, "user_not_found", "User not found.")
    return user


def create_user(
    db: Session,
    *,
    admin_user: User,
    email: str,
    full_name: str,
    role: str,
    password: str,
    ip_address: str | None,
) -> User:
    if user_repo.get_by_email_ci(db, email) is not None:
        raise AppError(409, "email_exists", "A user with this email already exists.")

    pw_hash = hash_password(password)
    created = user_repo.create_user(
        db,
        email=email,
        password_hash=pw_hash,
        full_name=full_name,
        role=role,
        is_active=True,
    )
    audit_repo.create_audit_log(
        db,
        action="user_created",
        entity_type="user",
        user_id=admin_user.id,
        entity_id=created.id,
        details={"role": created.role},
        ip_address=ip_address,
        attempted_email=None,
    )
    db.commit()
    db.refresh(created)
    return created


def update_user(
    db: Session,
    *,
    admin_user: User,
    user_id: int,
    full_name: str | None,
    role: str | None,
    is_active: bool | None,
    ip_address: str | None,
) -> User:
    target = get_user_or_404(db, user_id)

    removing_active_admin = (
        target.role == "admin"
        and target.is_active
        and ((role is not None and role != "admin") or (is_active is False))
    )
    if removing_active_admin and user_repo.count_active_admins(db) <= 1:
        raise AppError(
            409,
            "last_active_admin",
            "Cannot deactivate or demote the last active Admin.",
        )

    changed_fields: list[str] = []
    if full_name is not None and full_name.strip() != target.full_name:
        target.full_name = full_name.strip()
        changed_fields.append("full_name")
    if role is not None and role != target.role:
        target.role = role
        changed_fields.append("role")
    if is_active is not None and is_active != target.is_active:
        target.is_active = is_active
        changed_fields.append("is_active")

    if changed_fields:
        audit_repo.create_audit_log(
            db,
            action="user_updated",
            entity_type="user",
            user_id=admin_user.id,
            entity_id=target.id,
            details={"changed_fields": changed_fields},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
        db.refresh(target)

    return target
