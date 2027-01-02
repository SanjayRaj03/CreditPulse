"""Initial MVP schema matching docs/database/DATABASE_DESIGN.md (8 tables).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2027-01-02 16:00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('credit_analyst', 'admin')", name="ck_users_role_valid"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    # 2. customers
    op.create_table(
        "customers",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("customer_ref", sa.String(length=64), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_customers_created_by_users", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_customers"),
        sa.UniqueConstraint("customer_ref", name="uq_customers_customer_ref"),
    )
    op.create_index("ix_customers_full_name_lower", "customers", [sa.text("lower(full_name)")], unique=False)
    op.create_index("ix_customers_is_active", "customers", ["is_active"], unique=False)

    # 3. financial_profiles
    op.create_table(
        "financial_profiles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("income_total", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("loan_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("loan_annuity", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("income_type", sa.String(length=64), nullable=False),
        sa.Column("education_type", sa.String(length=64), nullable=False),
        sa.Column("housing_type", sa.String(length=64), nullable=False),
        sa.Column("owns_realty", sa.Boolean(), nullable=False),
        sa.Column("owns_car", sa.Boolean(), nullable=False),
        sa.Column("occupation_type", sa.String(length=64), nullable=True),
        sa.Column("no_employment_date", sa.Boolean(), nullable=False),
        sa.Column("employment_start_date", sa.Date(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("income_total > 0", name="ck_financial_profiles_income_total_positive"),
        sa.CheckConstraint("loan_amount > 0", name="ck_financial_profiles_loan_amount_positive"),
        sa.CheckConstraint("loan_annuity > 0", name="ck_financial_profiles_loan_annuity_positive"),
        sa.CheckConstraint(
            "income_type IN ('Working', 'Commercial associate', 'Pensioner', "
            "'State servant', 'Student', 'Unemployed', 'Maternity leave')",
            name="ck_financial_profiles_income_type_valid",
        ),
        sa.CheckConstraint(
            "education_type IN ('Secondary / secondary special', 'Higher education', "
            "'Incomplete higher', 'Lower secondary', 'Academic degree')",
            name="ck_financial_profiles_education_type_valid",
        ),
        sa.CheckConstraint(
            "housing_type IN ('House / apartment', 'With parents', 'Municipal apartment', "
            "'Rented apartment', 'Office apartment', 'Co-op apartment')",
            name="ck_financial_profiles_housing_type_valid",
        ),
        sa.CheckConstraint(
            "occupation_type IS NULL OR occupation_type IN ("
            "'Accountants', 'Cleaning staff', 'Cooking staff', 'Core staff', 'Drivers', "
            "'HR staff', 'High skill tech staff', 'IT staff', 'Laborers', 'Low-skill Laborers', "
            "'Managers', 'Medicine staff', 'Private service staff', 'Realty agents', "
            "'Sales staff', 'Secretaries', 'Security staff', 'Waiters/barmen staff')",
            name="ck_financial_profiles_occupation_type_valid",
        ),
        sa.CheckConstraint(
            "(employment_start_date IS NOT NULL AND no_employment_date = false) "
            "OR (employment_start_date IS NULL AND no_employment_date = true)",
            name="ck_financial_profiles_employment_date_xor",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customers.id"], name="fk_financial_profiles_customer_id_customers", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_profiles"),
        sa.UniqueConstraint("customer_id", name="uq_financial_profiles_customer_id"),
    )

    # 4. model_versions
    op.create_table(
        "model_versions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("version_label", sa.String(length=64), nullable=False),
        sa.Column("artifact_path", sa.String(length=512), nullable=False),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("feature_list", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("target_definition", sa.Text(), nullable=False),
        sa.Column("training_population", sa.Text(), nullable=False),
        sa.Column("shap_unit", sa.String(length=128), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_model_versions"),
        sa.UniqueConstraint("version_label", name="uq_model_versions_version_label"),
    )
    op.create_index(
        "uq_model_versions_single_active",
        "model_versions",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    # 5. predictions
    op.create_table(
        "predictions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("model_version_id", sa.BigInteger(), nullable=False),
        sa.Column("requested_by", sa.BigInteger(), nullable=False),
        sa.Column("probability", sa.Numeric(precision=8, scale=6), nullable=False),
        sa.Column("risk_category", sa.String(length=16), nullable=False),
        sa.Column("threshold_medium", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("threshold_high", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("shap_base_value", sa.Double(), nullable=False),
        sa.Column("input_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("probability >= 0 AND probability <= 1", name="ck_predictions_probability_range"),
        sa.CheckConstraint("risk_category IN ('low', 'medium', 'high')", name="ck_predictions_risk_category_valid"),
        sa.CheckConstraint(
            "threshold_medium > 0 AND threshold_medium < threshold_high AND threshold_high < 1",
            name="ck_predictions_thresholds_ordered",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customers.id"], name="fk_predictions_customer_id_customers", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_predictions_model_version_id_model_versions",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"], ["users.id"], name="fk_predictions_requested_by_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_predictions"),
    )
    op.create_index(
        "ix_predictions_customer_created_desc",
        "predictions",
        ["customer_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index("ix_predictions_risk_category", "predictions", ["risk_category"], unique=False)
    op.create_index("ix_predictions_created_at", "predictions", ["created_at"], unique=False)
    op.create_index("ix_predictions_model_version_id", "predictions", ["model_version_id"], unique=False)

    # 6. prediction_explanations
    op.create_table(
        "prediction_explanations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("prediction_id", sa.BigInteger(), nullable=False),
        sa.Column("feature_name", sa.String(length=64), nullable=False),
        sa.Column("shap_value", sa.Double(), nullable=False),
        sa.Column("rank_by_impact", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint("rank_by_impact >= 1", name="ck_prediction_explanations_rank_by_impact_positive"),
        sa.ForeignKeyConstraint(
            ["prediction_id"],
            ["predictions.id"],
            name="fk_prediction_explanations_prediction_id_predictions",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_prediction_explanations"),
        sa.UniqueConstraint("prediction_id", "feature_name", name="uq_prediction_explanations_pred_feat"),
    )

    # 7. system_settings
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name="fk_system_settings_updated_by_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("key", name="pk_system_settings"),
    )

    # 8. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("attempted_email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_audit_logs_user_id_users", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"], unique=False)
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"], unique=False)
    op.create_index(
        "ix_audit_logs_attempted_email_created", "audit_logs", ["attempted_email", "created_at"], unique=False
    )
    op.create_index("ix_audit_logs_ip_created", "audit_logs", ["ip_address", "created_at"], unique=False)
    op.create_index("ix_audit_logs_action_created", "audit_logs", ["action", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("system_settings")
    op.drop_table("prediction_explanations")
    op.drop_table("predictions")
    op.drop_table("model_versions")
    op.drop_table("financial_profiles")
    op.drop_table("customers")
    op.drop_table("users")
