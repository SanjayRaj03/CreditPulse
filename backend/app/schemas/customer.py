"""Pydantic schemas for Customer Management endpoints (API_DESIGN.md)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.models.entities import (
    ALLOWED_EDUCATION_TYPES,
    ALLOWED_HOUSING_TYPES,
    ALLOWED_INCOME_TYPES,
    ALLOWED_OCCUPATION_TYPES,
)

CustomerSortLiteral = Literal["created_at", "customer_ref", "full_name"]


def _validate_amount_two_decimals(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("Amount must be a finite number.")
    if value <= 0:
        raise ValueError("Amount must be greater than 0.")
    # exponent < -2 means more than 2 decimal places (e.g. Decimal("100.123") -> exponent -3)
    exp = value.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("Amount may have at most 2 decimal places.")
    return value.quantize(Decimal("0.01"))


class FinancialProfileInput(BaseModel):
    """Complete borrower financial profile (rejects excluded and calculated fields)."""

    model_config = ConfigDict(extra="forbid")

    income_total: Decimal
    loan_amount: Decimal
    loan_annuity: Decimal
    income_type: str
    education_type: str
    housing_type: str
    owns_realty: bool
    owns_car: bool
    occupation_type: str | None = None
    no_employment_date: bool
    employment_start_date: date | None = None

    @field_validator("income_total", "loan_amount", "loan_annuity")
    @classmethod
    def check_amount(cls, v: Decimal) -> Decimal:
        return _validate_amount_two_decimals(v)

    @field_validator("income_type")
    @classmethod
    def check_income_type(cls, v: str) -> str:
        if v not in ALLOWED_INCOME_TYPES:
            raise ValueError(f"income_type must be one of: {', '.join(ALLOWED_INCOME_TYPES)}.")
        return v

    @field_validator("education_type")
    @classmethod
    def check_education_type(cls, v: str) -> str:
        if v not in ALLOWED_EDUCATION_TYPES:
            raise ValueError(f"education_type must be one of: {', '.join(ALLOWED_EDUCATION_TYPES)}.")
        return v

    @field_validator("housing_type")
    @classmethod
    def check_housing_type(cls, v: str) -> str:
        if v not in ALLOWED_HOUSING_TYPES:
            raise ValueError(f"housing_type must be one of: {', '.join(ALLOWED_HOUSING_TYPES)}.")
        return v

    @field_validator("occupation_type")
    @classmethod
    def check_occupation_type(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in ALLOWED_OCCUPATION_TYPES:
            raise ValueError("occupation_type must be null or one of the 18 allowed dataset labels.")
        return v

    @model_validator(mode="after")
    def check_employment_rule(self) -> FinancialProfileInput:
        has_date = self.employment_start_date is not None
        if has_date and self.no_employment_date:
            raise ValueError(
                "employment_start_date and no_employment_date=true cannot both be set."
            )
        if not has_date and not self.no_employment_date:
            raise ValueError(
                "Provide either employment_start_date or set no_employment_date=true."
            )
        if self.employment_start_date is not None:
            today_utc = datetime.now(timezone.utc).date()
            if self.employment_start_date > today_utc:
                raise ValueError("employment_start_date cannot be in the future (UTC).")
        return self


class FinancialProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    income_total: Decimal
    loan_amount: Decimal
    loan_annuity: Decimal
    income_type: str
    education_type: str
    housing_type: str
    owns_realty: bool
    owns_car: bool
    occupation_type: str | None
    no_employment_date: bool
    employment_start_date: date | None
    updated_at: datetime


class CustomerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_ref: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=255)
    financial_profile: FinancialProfileInput


class CustomerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=255)


class LatestPredictionSummary(BaseModel):
    id: int
    probability: Decimal
    risk_category: str
    model_version_id: int
    created_at: datetime


class CustomerListItem(BaseModel):
    id: int
    customer_ref: str
    full_name: str
    is_active: bool
    latest_risk_category: str | None = None
    created_at: datetime
    updated_at: datetime


class CustomerDetailResponse(BaseModel):
    id: int
    customer_ref: str
    full_name: str
    is_active: bool
    created_by: int
    created_at: datetime
    updated_at: datetime
    financial_profile: FinancialProfileResponse
    latest_prediction: LatestPredictionSummary | None = None


class PaginatedCustomersResponse(BaseModel):
    items: list[CustomerListItem]
    page: int
    page_size: int
    total: int
