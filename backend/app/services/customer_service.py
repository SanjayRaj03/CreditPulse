"""Customer management business logic (API_DESIGN.md, DATABASE_DESIGN.md).

- Creates customer + financial_profile + audit log in ONE atomic transaction.
- Validates every financial profile through the shared ML feature module
  (`ml.features.builder.build_features_for_profile`) so saved profiles are guaranteed
  consistent with the ML pipeline's rules (employment XOR, non-future UTC date, >0 amounts).
- Never writes financial values into `audit_logs.details` (field names only).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.models.entities import Customer, FinancialProfile, Prediction, User
from backend.app.repositories import audit_repo, customer_repo
from backend.app.schemas.customer import FinancialProfileInput
from ml.features.builder import AppProfileInput, build_features_for_profile

PROFILE_FIELDS: tuple[str, ...] = (
    "income_total",
    "loan_amount",
    "loan_annuity",
    "income_type",
    "education_type",
    "housing_type",
    "owns_realty",
    "owns_car",
    "occupation_type",
    "no_employment_date",
    "employment_start_date",
)


def _validate_with_shared_feature_module(profile_in: FinancialProfileInput) -> None:
    """Validate financial profile against the shared ML feature module (defense in depth)."""
    app_input = AppProfileInput(
        income_total=float(profile_in.income_total),
        loan_amount=float(profile_in.loan_amount),
        loan_annuity=float(profile_in.loan_annuity),
        income_type=profile_in.income_type,
        education_type=profile_in.education_type,
        housing_type=profile_in.housing_type,
        owns_realty=profile_in.owns_realty,
        owns_car=profile_in.owns_car,
        occupation_type=profile_in.occupation_type,
        employment_start_date=profile_in.employment_start_date,
        no_employment_date=profile_in.no_employment_date,
    )
    try:
        build_features_for_profile(app_input, assessment_date_utc=datetime.now(timezone.utc).date())
    except ValueError as exc:
        raise AppError(422, "validation_error", str(exc)) from exc


def get_customer_or_404(db: Session, customer_id: int) -> Customer:
    customer = customer_repo.get_by_id(db, customer_id)
    if customer is None:
        raise AppError(404, "customer_not_found", "Customer not found.")
    return customer


def get_customer_detail(db: Session, customer_id: int) -> tuple[Customer, Prediction | None]:
    customer = get_customer_or_404(db, customer_id)
    latest_pred = customer_repo.get_latest_prediction(db, customer.id)
    return customer, latest_pred


def list_customers(
    db: Session,
    *,
    search: str | None,
    is_active: bool | None,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[tuple[Customer, str | None]], int]:
    return customer_repo.list_paginated(
        db,
        search=search,
        is_active=is_active,
        sort=sort,
        page=page,
        page_size=page_size,
    )


def create_customer_with_profile(
    db: Session,
    *,
    actor: User,
    customer_ref: str,
    full_name: str,
    profile_in: FinancialProfileInput,
    ip_address: str | None,
) -> Customer:
    """Create customer, financial_profile, and audit entry in ONE atomic transaction."""
    clean_ref = customer_ref.strip()
    if customer_repo.get_by_ref(db, clean_ref) is not None:
        raise AppError(409, "customer_ref_exists", "A customer with this reference already exists.")

    _validate_with_shared_feature_module(profile_in)

    try:
        customer = customer_repo.create_customer(
            db,
            customer_ref=clean_ref,
            full_name=full_name,
            created_by=actor.id,
        )
        profile = customer_repo.create_financial_profile(
            db,
            customer_id=customer.id,
            income_total=profile_in.income_total,
            loan_amount=profile_in.loan_amount,
            loan_annuity=profile_in.loan_annuity,
            income_type=profile_in.income_type,
            education_type=profile_in.education_type,
            housing_type=profile_in.housing_type,
            owns_realty=profile_in.owns_realty,
            owns_car=profile_in.owns_car,
            occupation_type=profile_in.occupation_type,
            no_employment_date=profile_in.no_employment_date,
            employment_start_date=profile_in.employment_start_date,
        )
        # Audit log contains NO financial values
        audit_repo.create_audit_log(
            db,
            action="customer_created",
            entity_type="customer",
            user_id=actor.id,
            entity_id=customer.id,
            details={"customer_ref": customer.customer_ref, "has_financial_profile": True},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(customer)
    db.refresh(profile)
    customer.financial_profile = profile
    return customer


def update_customer_name(
    db: Session,
    *,
    actor: User,
    customer_id: int,
    full_name: str,
    ip_address: str | None,
) -> tuple[Customer, Prediction | None]:
    customer = get_customer_or_404(db, customer_id)
    if not customer.is_active:
        raise AppError(409, "customer_inactive", "Cannot edit a deactivated customer.")

    new_name = full_name.strip()
    if new_name != customer.full_name:
        customer.full_name = new_name
        audit_repo.create_audit_log(
            db,
            action="customer_updated",
            entity_type="customer",
            user_id=actor.id,
            entity_id=customer.id,
            details={"changed_fields": ["full_name"]},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
        db.refresh(customer)

    latest_pred = customer_repo.get_latest_prediction(db, customer.id)
    return customer, latest_pred


def replace_financial_profile(
    db: Session,
    *,
    actor: User,
    customer_id: int,
    profile_in: FinancialProfileInput,
    ip_address: str | None,
) -> FinancialProfile:
    """Replace the customer's financial profile without altering any stored predictions."""
    customer = get_customer_or_404(db, customer_id)
    if not customer.is_active:
        raise AppError(409, "customer_inactive", "Cannot edit the profile of a deactivated customer.")
    if customer.financial_profile is None:
        raise AppError(404, "profile_not_found", "Financial profile not found.")

    _validate_with_shared_feature_module(profile_in)

    profile = customer.financial_profile
    changed_fields: list[str] = []
    for field in PROFILE_FIELDS:
        new_val = getattr(profile_in, field)
        if getattr(profile, field) != new_val:
            setattr(profile, field, new_val)
            changed_fields.append(field)

    if changed_fields:
        # Audit log records field NAMES only — never financial amounts or values
        audit_repo.create_audit_log(
            db,
            action="financial_profile_updated",
            entity_type="customer",
            user_id=actor.id,
            entity_id=customer.id,
            details={"changed_fields": changed_fields},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
        db.refresh(profile)

    return profile


def set_customer_active_status(
    db: Session,
    *,
    admin: User,
    customer_id: int,
    is_active: bool,
    ip_address: str | None,
) -> tuple[Customer, Prediction | None]:
    """Admin-only deactivate or reactivate a customer (customers are never deleted)."""
    customer = get_customer_or_404(db, customer_id)
    if customer.is_active != is_active:
        customer.is_active = is_active
        audit_repo.create_audit_log(
            db,
            action="customer_reactivated" if is_active else "customer_deactivated",
            entity_type="customer",
            user_id=admin.id,
            entity_id=customer.id,
            details={"customer_ref": customer.customer_ref},
            ip_address=ip_address,
            attempted_email=None,
        )
        db.commit()
        db.refresh(customer)

    latest_pred = customer_repo.get_latest_prediction(db, customer.id)
    return customer, latest_pred
