"""SQLAlchemy ORM models matching docs/database/DATABASE_DESIGN.md (MVP 8 tables).

All allowed-value lists, ranges, XOR rules, RESTRICT foreign keys, unique constraints,
and indexes match the approved database design and Phase 3 data dictionary.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database.base import Base

ALLOWED_ROLES: tuple[str, ...] = ("credit_analyst", "admin")
ALLOWED_RISK_CATEGORIES: tuple[str, ...] = ("low", "medium", "high")

# Exact original dataset labels from docs/data/DATA_DICTIONARY.md (cash-loans subset)
ALLOWED_INCOME_TYPES: tuple[str, ...] = (
    "Working",
    "Commercial associate",
    "Pensioner",
    "State servant",
    "Student",
    "Unemployed",
    "Maternity leave",
)
ALLOWED_EDUCATION_TYPES: tuple[str, ...] = (
    "Secondary / secondary special",
    "Higher education",
    "Incomplete higher",
    "Lower secondary",
    "Academic degree",
)
ALLOWED_HOUSING_TYPES: tuple[str, ...] = (
    "House / apartment",
    "With parents",
    "Municipal apartment",
    "Rented apartment",
    "Office apartment",
    "Co-op apartment",
)
ALLOWED_OCCUPATION_TYPES: tuple[str, ...] = (
    "Accountants",
    "Cleaning staff",
    "Cooking staff",
    "Core staff",
    "Drivers",
    "HR staff",
    "High skill tech staff",
    "IT staff",
    "Laborers",
    "Low-skill Laborers",
    "Managers",
    "Medicine staff",
    "Private service staff",
    "Realty agents",
    "Sales staff",
    "Secretaries",
    "Security staff",
    "Waiters/barmen staff",
)


def _sql_in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({_sql_in_list(ALLOWED_ROLES)})", name="role_valid"),
        Index("uq_users_email_lower", func.lower(text("email")), unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    created_customers: Mapped[list[Customer]] = relationship(back_populates="creator")
    requested_predictions: Mapped[list[Prediction]] = relationship(back_populates="requester")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("customer_ref", name="uq_customers_customer_ref"),
        Index("ix_customers_full_name_lower", func.lower(text("full_name"))),
        Index("ix_customers_is_active", "is_active"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    creator: Mapped[User] = relationship(back_populates="created_customers")
    financial_profile: Mapped[FinancialProfile | None] = relationship(
        back_populates="customer", uselist=False
    )
    predictions: Mapped[list[Prediction]] = relationship(back_populates="customer")


class FinancialProfile(Base):
    __tablename__ = "financial_profiles"
    __table_args__ = (
        UniqueConstraint("customer_id", name="uq_financial_profiles_customer_id"),
        CheckConstraint("income_total > 0", name="income_total_positive"),
        CheckConstraint("loan_amount > 0", name="loan_amount_positive"),
        CheckConstraint("loan_annuity > 0", name="loan_annuity_positive"),
        CheckConstraint(
            f"income_type IN ({_sql_in_list(ALLOWED_INCOME_TYPES)})", name="income_type_valid"
        ),
        CheckConstraint(
            f"education_type IN ({_sql_in_list(ALLOWED_EDUCATION_TYPES)})", name="education_type_valid"
        ),
        CheckConstraint(
            f"housing_type IN ({_sql_in_list(ALLOWED_HOUSING_TYPES)})", name="housing_type_valid"
        ),
        CheckConstraint(
            f"occupation_type IS NULL OR occupation_type IN ({_sql_in_list(ALLOWED_OCCUPATION_TYPES)})",
            name="occupation_type_valid",
        ),
        CheckConstraint(
            "(employment_start_date IS NOT NULL AND no_employment_date = false) "
            "OR (employment_start_date IS NULL AND no_employment_date = true)",
            name="employment_date_xor",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    income_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    loan_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    loan_annuity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    income_type: Mapped[str] = mapped_column(String(64), nullable=False)
    education_type: Mapped[str] = mapped_column(String(64), nullable=False)
    housing_type: Mapped[str] = mapped_column(String(64), nullable=False)
    owns_realty: Mapped[bool] = mapped_column(Boolean, nullable=False)
    owns_car: Mapped[bool] = mapped_column(Boolean, nullable=False)
    occupation_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    no_employment_date: Mapped[bool] = mapped_column(Boolean, nullable=False)
    employment_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    customer: Mapped[Customer] = relationship(back_populates="financial_profile")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("version_label", name="uq_model_versions_version_label"),
        Index(
            "uq_model_versions_single_active",
            "is_active",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_label: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_list: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    target_definition: Mapped[str] = mapped_column(Text, nullable=False)
    training_population: Mapped[str] = mapped_column(Text, nullable=False)
    shap_unit: Mapped[str] = mapped_column(String(128), nullable=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    predictions: Mapped[list[Prediction]] = relationship(back_populates="model_version")


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint("probability >= 0 AND probability <= 1", name="probability_range"),
        CheckConstraint(
            f"risk_category IN ({_sql_in_list(ALLOWED_RISK_CATEGORIES)})",
            name="risk_category_valid",
        ),
        CheckConstraint(
            "threshold_medium > 0 AND threshold_medium < threshold_high AND threshold_high < 1",
            name="thresholds_ordered",
        ),
        Index("ix_predictions_customer_created_desc", "customer_id", text("created_at DESC")),
        Index("ix_predictions_risk_category", "risk_category"),
        Index("ix_predictions_created_at", "created_at"),
        Index("ix_predictions_model_version_id", "model_version_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    model_version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    probability: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    risk_category: Mapped[str] = mapped_column(String(16), nullable=False)
    threshold_medium: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    threshold_high: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    shap_base_value: Mapped[float] = mapped_column(Double, nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    customer: Mapped[Customer] = relationship(back_populates="predictions")
    model_version: Mapped[ModelVersion] = relationship(back_populates="predictions")
    requester: Mapped[User] = relationship(back_populates="requested_predictions")
    explanations: Mapped[list[PredictionExplanation]] = relationship(back_populates="prediction")


class PredictionExplanation(Base):
    __tablename__ = "prediction_explanations"
    __table_args__ = (
        UniqueConstraint("prediction_id", "feature_name", name="uq_prediction_explanations_pred_feat"),
        CheckConstraint("rank_by_impact >= 1", name="rank_by_impact_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    prediction_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("predictions.id", ondelete="RESTRICT"), nullable=False
    )
    feature_name: Mapped[str] = mapped_column(String(64), nullable=False)
    shap_value: Mapped[float] = mapped_column(Double, nullable=False)
    rank_by_impact: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    prediction: Mapped[Prediction] = relationship(back_populates="explanations")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Nullable so operator scripts (e.g. model release) can seed initial thresholds before any Admin exists
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_user_id", "user_id"),
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
        Index("ix_audit_logs_attempted_email_created", "attempted_email", "created_at"),
        Index("ix_audit_logs_ip_created", "ip_address", "created_at"),
        Index("ix_audit_logs_action_created", "action", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempted_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
