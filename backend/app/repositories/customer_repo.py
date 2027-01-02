"""Repository for customer and financial_profile persistence (SQLAlchemy ORM only)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.app.models.entities import Customer, FinancialProfile, Prediction


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards so '%' and '_' are matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_by_id(db: Session, customer_id: int) -> Customer | None:
    stmt = (
        select(Customer)
        .options(joinedload(Customer.financial_profile))
        .where(Customer.id == customer_id)
    )
    return db.scalar(stmt)


def get_by_ref(db: Session, customer_ref: str) -> Customer | None:
    return db.scalar(select(Customer).where(Customer.customer_ref == customer_ref.strip()))


def get_latest_prediction(db: Session, customer_id: int) -> Prediction | None:
    stmt = (
        select(Prediction)
        .where(Prediction.customer_id == customer_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def list_paginated(
    db: Session,
    *,
    search: str | None,
    is_active: bool | None,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[tuple[Customer, str | None]], int]:
    """Return paginated customers with their latest risk_category (if any) and total count."""
    base_filter = []
    if is_active is not None:
        base_filter.append(Customer.is_active.is_(is_active))
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        base_filter.append(
            or_(
                func.lower(Customer.customer_ref).like(pattern, escape="\\"),
                func.lower(Customer.full_name).like(pattern, escape="\\"),
            )
        )

    count_stmt = select(func.count(Customer.id)).where(*base_filter)
    total = int(db.scalar(count_stmt) or 0)

    # Correlated scalar subquery for each customer's latest risk_category
    latest_risk_sq = (
        select(Prediction.risk_category)
        .where(Prediction.customer_id == Customer.id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(1)
        .correlate(Customer)
        .scalar_subquery()
    )

    if sort == "customer_ref":
        order_cols = (Customer.customer_ref.asc(), Customer.id.asc())
    elif sort == "full_name":
        order_cols = (func.lower(Customer.full_name).asc(), Customer.id.asc())
    else:
        # Default: newest first (created_at DESC)
        order_cols = (Customer.created_at.desc(), Customer.id.desc())

    offset = (page - 1) * page_size
    stmt = (
        select(Customer, latest_risk_sq.label("latest_risk_category"))
        .where(*base_filter)
        .order_by(*order_cols)
        .offset(offset)
        .limit(page_size)
    )
    rows = [(row[0], row[1]) for row in db.execute(stmt).all()]
    return rows, total


def create_customer(
    db: Session,
    *,
    customer_ref: str,
    full_name: str,
    created_by: int,
) -> Customer:
    customer = Customer(
        customer_ref=customer_ref.strip(),
        full_name=full_name.strip(),
        is_active=True,
        created_by=created_by,
    )
    db.add(customer)
    db.flush()
    return customer


def create_financial_profile(
    db: Session,
    *,
    customer_id: int,
    income_total: Decimal,
    loan_amount: Decimal,
    loan_annuity: Decimal,
    income_type: str,
    education_type: str,
    housing_type: str,
    owns_realty: bool,
    owns_car: bool,
    occupation_type: str | None,
    no_employment_date: bool,
    employment_start_date: date | None,
) -> FinancialProfile:
    profile = FinancialProfile(
        customer_id=customer_id,
        income_total=income_total,
        loan_amount=loan_amount,
        loan_annuity=loan_annuity,
        income_type=income_type,
        education_type=education_type,
        housing_type=housing_type,
        owns_realty=owns_realty,
        owns_car=owns_car,
        occupation_type=occupation_type,
        no_employment_date=no_employment_date,
        employment_start_date=employment_start_date,
    )
    db.add(profile)
    db.flush()
    return profile
