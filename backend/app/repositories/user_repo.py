"""Repository for user persistence (SQLAlchemy ORM only, no business rules)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.entities import User


def get_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_by_email_ci(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def list_paginated(db: Session, *, page: int, page_size: int) -> tuple[list[User], int]:
    total = int(db.scalar(select(func.count(User.id))) or 0)
    offset = (page - 1) * page_size
    stmt = select(User).order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(page_size)
    items = list(db.scalars(stmt).all())
    return items, total


def count_active_admins(db: Session) -> int:
    stmt = select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))
    return int(db.scalar(stmt) or 0)


def any_admin_exists(db: Session) -> bool:
    stmt = select(User.id).where(User.role == "admin").limit(1)
    return db.scalar(stmt) is not None


def create_user(
    db: Session,
    *,
    email: str,
    password_hash: str,
    full_name: str,
    role: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=email.strip().lower(),
        password_hash=password_hash,
        full_name=full_name.strip(),
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.flush()
    return user
