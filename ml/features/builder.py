"""Shared feature module for CreditPulse (offline training and live API inference).

Design rules enforced (see docs/data/DATA_DICTIONARY.md and docs/ml/PREPROCESSING_PLAN.md):
- Single source of truth for the 14 canonical model features (9 entered + 5 calculated).
- Stateless and deterministic: performs NO fitting (no imputation medians, no 99.5th
  percentile caps, no rare-category grouping, no scaling, no encoding). Those belong
  strictly in the Phase 4 preprocessing pipeline fitted on training data only.
- Ratios are calculated from raw values first, matching the approved outlier rule.
- Both raw Home Credit rows and live application profiles pass through the exact same
  `build_features_df` function, guaranteeing training/serving feature parity.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

import numpy as np
import pandas as pd

DAYS_EMPLOYED_PLACEHOLDER = 365243
# Fixed UTC reference date used solely to convert relative DAYS_EMPLOYED offsets into
# calendar dates in the app input format. Because `employment_days` is computed as
# `(assessment_date - employment_start_date).days` using the same date, the exact
# calendar day cancels out and recovers `abs(DAYS_EMPLOYED)` exactly.
DEFAULT_DATASET_REFERENCE_DATE = date(2020, 1, 1)

APP_INPUT_COLUMNS: tuple[str, ...] = (
    "income_total",
    "loan_amount",
    "loan_annuity",
    "income_type",
    "education_type",
    "housing_type",
    "owns_realty",
    "owns_car",
    "occupation_type",
    "employment_start_date",
    "no_employment_date",
)

MODEL_FEATURE_COLUMNS: tuple[str, ...] = (
    "income_total",
    "loan_amount",
    "loan_annuity",
    "income_type",
    "education_type",
    "housing_type",
    "owns_realty",
    "owns_car",
    "occupation_type",
    "employment_days",
    "employment_days_missing",
    "loan_to_income_ratio",
    "payment_to_income_ratio",
    "implied_loan_term",
)

DATASET_TO_APP_REQUIRED_COLUMNS: tuple[str, ...] = (
    "AMT_INCOME_TOTAL",
    "AMT_CREDIT",
    "AMT_ANNUITY",
    "NAME_INCOME_TYPE",
    "NAME_EDUCATION_TYPE",
    "NAME_HOUSING_TYPE",
    "FLAG_OWN_REALTY",
    "FLAG_OWN_CAR",
    "OCCUPATION_TYPE",
    "DAYS_EMPLOYED",
)


@dataclass(frozen=True)
class AppProfileInput:
    """Borrower financial profile in the application/API input format."""

    income_total: float
    loan_amount: float
    loan_annuity: float | None
    income_type: str
    education_type: str
    housing_type: str
    owns_realty: bool
    owns_car: bool
    occupation_type: str | None
    employment_start_date: date | None
    no_employment_date: bool


def _map_yn_to_bool(series: pd.Series, col_name: str) -> pd.Series:
    """Map Home Credit 'Y'/'N' flag column to strict booleans."""
    invalid_mask = ~series.isin(["Y", "N"])
    if invalid_mask.any():
        bad_vals = series.loc[invalid_mask].unique().tolist()[:5]
        raise ValueError(f"Column '{col_name}' contains invalid flag values: {bad_vals}. Expected 'Y' or 'N'.")
    return series == "Y"


def map_dataset_to_app_format(
    df: pd.DataFrame,
    reference_date: date = DEFAULT_DATASET_REFERENCE_DATE,
) -> pd.DataFrame:
    """Map raw Home Credit dataset columns to the application input format.

    Converts:
    - Raw column names -> canonical database/API field names (`APP_INPUT_COLUMNS`).
    - `FLAG_OWN_REALTY`, `FLAG_OWN_CAR` ('Y'/'N') -> booleans.
    - `DAYS_EMPLOYED`:
        - `365243` or null -> `no_employment_date = True`, `employment_start_date = None`.
        - `<= 0` -> `no_employment_date = False`, `employment_start_date = reference_date + DAYS_EMPLOYED days`.
        - Any other positive value -> raises ValueError.
    - `OCCUPATION_TYPE` missing values -> `None` (preserved as missing for Phase 4 pipeline).

    Args:
        df: Raw DataFrame containing the 10 approved Home Credit source columns.
        reference_date: Fixed UTC reference date for relative `DAYS_EMPLOYED` conversion.

    Returns:
        DataFrame with exact columns `APP_INPUT_COLUMNS` and the same index as `df`.
    """
    missing_cols = [c for c in DATASET_TO_APP_REQUIRED_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Dataset is missing required columns for mapping: {missing_cols}")

    days_emp = pd.to_numeric(df["DAYS_EMPLOYED"], errors="raise")
    is_placeholder_or_na = days_emp.isna() | (days_emp == DAYS_EMPLOYED_PLACEHOLDER)
    invalid_positive = (~is_placeholder_or_na) & (days_emp > 0)
    if invalid_positive.any():
        bad_vals = days_emp.loc[invalid_positive].unique().tolist()[:5]
        raise ValueError(
            f"DAYS_EMPLOYED contains unexpected positive values other than "
            f"{DAYS_EMPLOYED_PLACEHOLDER}: {bad_vals}"
        )

    ref_ts = pd.Timestamp(reference_date)
    valid_offsets = days_emp.where(~is_placeholder_or_na, other=np.nan)
    start_ts = ref_ts + pd.to_timedelta(valid_offsets, unit="D")
    # Convert valid timestamps to Python date objects and NaT to None
    start_dates = pd.Series(
        [ts.date() if pd.notna(ts) else None for ts in start_ts],
        index=df.index,
        dtype=object,
    )

    occ = df["OCCUPATION_TYPE"].where(df["OCCUPATION_TYPE"].notna(), other=None)

    mapped = pd.DataFrame(
        {
            "income_total": pd.to_numeric(df["AMT_INCOME_TOTAL"], errors="raise").astype(float),
            "loan_amount": pd.to_numeric(df["AMT_CREDIT"], errors="raise").astype(float),
            "loan_annuity": pd.to_numeric(df["AMT_ANNUITY"], errors="raise").astype(float),
            "income_type": df["NAME_INCOME_TYPE"].astype(object),
            "education_type": df["NAME_EDUCATION_TYPE"].astype(object),
            "housing_type": df["NAME_HOUSING_TYPE"].astype(object),
            "owns_realty": _map_yn_to_bool(df["FLAG_OWN_REALTY"], "FLAG_OWN_REALTY"),
            "owns_car": _map_yn_to_bool(df["FLAG_OWN_CAR"], "FLAG_OWN_CAR"),
            "occupation_type": occ.astype(object),
            "employment_start_date": start_dates,
            "no_employment_date": is_placeholder_or_na.astype(bool),
        },
        index=df.index,
    )
    return mapped[list(APP_INPUT_COLUMNS)]


def _validate_positive_numeric(series: pd.Series, col_name: str, *, allow_missing: bool) -> pd.Series:
    """Validate that a numeric series is finite and strictly > 0."""
    try:
        numeric = pd.to_numeric(series, errors="raise").astype(float)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Column '{col_name}' must contain numeric values.") from exc

    if not allow_missing and numeric.isna().any():
        raise ValueError(f"Column '{col_name}' contains missing values, which are not allowed.")

    non_null = numeric.dropna()
    if (~np.isfinite(non_null)).any():
        raise ValueError(f"Column '{col_name}' must contain finite values.")

    if (non_null <= 0).any():
        raise ValueError(f"Column '{col_name}' must be strictly greater than 0.")

    return numeric


def build_features_df(
    app_df: pd.DataFrame,
    assessment_date: date,
    *,
    allow_missing_annuity: bool = False,
) -> pd.DataFrame:
    """Build the 14 canonical model features from app-format borrower records.

    Shared by both offline training and live API inference. Computes:
    - `employment_days`: non-negative days between `employment_start_date` and
      `assessment_date`, or `NaN` when `no_employment_date` is True.
    - `employment_days_missing`: `1` when `no_employment_date` is True, else `0`.
    - `loan_to_income_ratio`: `loan_amount / income_total` (raw values).
    - `payment_to_income_ratio`: `loan_annuity / income_total` (raw values; `NaN` if annuity missing).
    - `implied_loan_term`: `loan_amount / loan_annuity` (raw values; `NaN` if annuity missing).

    Args:
        app_df: DataFrame with columns matching `APP_INPUT_COLUMNS`.
        assessment_date: Assessment date in UTC (`datetime.date`).
        allow_missing_annuity: False for live API inference (annuity required at entry);
            True for offline Home Credit training data (which has 12 missing annuities).

    Returns:
        DataFrame with exact columns `MODEL_FEATURE_COLUMNS` and the same index as `app_df`.
    """
    missing_cols = [c for c in APP_INPUT_COLUMNS if c not in app_df.columns]
    if missing_cols:
        raise ValueError(f"App input is missing required columns: {missing_cols}")

    income_total = _validate_positive_numeric(app_df["income_total"], "income_total", allow_missing=False)
    loan_amount = _validate_positive_numeric(app_df["loan_amount"], "loan_amount", allow_missing=False)
    loan_annuity = _validate_positive_numeric(
        app_df["loan_annuity"], "loan_annuity", allow_missing=allow_missing_annuity
    )

    if app_df["no_employment_date"].isna().any():
        raise ValueError("Column 'no_employment_date' must not contain missing values.")
    no_emp_flag = app_df["no_employment_date"].astype(bool)

    start_dates_ts = pd.to_datetime(app_df["employment_start_date"], errors="coerce")
    has_start_date = start_dates_ts.notna()

    # Check if any non-null raw value failed date parsing
    raw_non_null = app_df["employment_start_date"].notna()
    if (raw_non_null & ~has_start_date).any():
        raise ValueError("Column 'employment_start_date' contains invalid date values.")

    # Enforce XOR rule from DATABASE_DESIGN.md:
    # Exactly one of `employment_start_date` (non-null) or `no_employment_date == True`.
    both_set = has_start_date & no_emp_flag
    neither_set = (~has_start_date) & (~no_emp_flag)
    if both_set.any():
        raise ValueError(
            "Invalid employment input: 'employment_start_date' and 'no_employment_date=True' "
            "cannot both be set."
        )
    if neither_set.any():
        raise ValueError(
            "Invalid employment input: either 'employment_start_date' must be provided or "
            "'no_employment_date' must be True."
        )

    assess_ts = pd.Timestamp(assessment_date)
    raw_days = (assess_ts - start_dates_ts).dt.days
    if (raw_days.dropna() < 0).any():
        raise ValueError(
            f"Invalid employment input: 'employment_start_date' cannot be after "
            f"assessment_date ({assessment_date.isoformat()})."
        )

    employment_days = raw_days.astype(float)
    employment_days_missing = no_emp_flag.astype("int64")

    # Ratios calculated from raw values first (approved outlier rule).
    loan_to_income_ratio = loan_amount / income_total
    payment_to_income_ratio = loan_annuity / income_total
    implied_loan_term = loan_amount / loan_annuity

    occ = app_df["occupation_type"].where(app_df["occupation_type"].notna(), other=None)

    features = pd.DataFrame(
        {
            "income_total": income_total,
            "loan_amount": loan_amount,
            "loan_annuity": loan_annuity,
            "income_type": app_df["income_type"].astype(object),
            "education_type": app_df["education_type"].astype(object),
            "housing_type": app_df["housing_type"].astype(object),
            "owns_realty": app_df["owns_realty"].astype(bool),
            "owns_car": app_df["owns_car"].astype(bool),
            "occupation_type": occ.astype(object),
            "employment_days": employment_days,
            "employment_days_missing": employment_days_missing,
            "loan_to_income_ratio": loan_to_income_ratio,
            "payment_to_income_ratio": payment_to_income_ratio,
            "implied_loan_term": implied_loan_term,
        },
        index=app_df.index,
    )
    return features[list(MODEL_FEATURE_COLUMNS)]


def build_features_for_profile(
    profile: AppProfileInput,
    assessment_date_utc: date,
) -> pd.DataFrame:
    """Build a single-row model feature DataFrame for live API inference.

    Enforces `allow_missing_annuity=False` because `loan_annuity` is required at entry.
    """
    app_df = pd.DataFrame([asdict(profile)])
    return build_features_df(app_df, assessment_date=assessment_date_utc, allow_missing_annuity=False)


def build_features_from_dataset(
    raw_df: pd.DataFrame,
    reference_date: date = DEFAULT_DATASET_REFERENCE_DATE,
) -> pd.DataFrame:
    """Map raw Home Credit rows to app format and build the 14 model features.

    Used by the offline training and validation pipeline. Passes through
    `map_dataset_to_app_format` -> `build_features_df` so training and live inference
    execute the exact same feature logic.
    """
    app_df = map_dataset_to_app_format(raw_df, reference_date=reference_date)
    return build_features_df(app_df, assessment_date=reference_date, allow_missing_annuity=True)
