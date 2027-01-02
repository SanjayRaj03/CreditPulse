"""Stateful scikit-learn preprocessing pipeline for CreditPulse (Phase 4).

Implements the exact approved rules from docs/ml/PREPROCESSING_PLAN.md and
docs/data/DATA_QUALITY_REPORT.md:
- Fitted on the training split ONLY (zero data leakage).
- Expects the 14 canonical columns produced by Stage 1 (`ml.features.builder`),
  where ratios have already been calculated from raw values.
- Caps `income_total`, `loan_amount`, `loan_annuity`, `loan_to_income_ratio`,
  and `payment_to_income_ratio` at the training 99.5th percentile (no rows dropped).
- Groups `income_type` categories with < 100 training rows into `"Other"`,
  merges `education_type == "Academic degree"` into `"Higher education"`,
  and fills missing `occupation_type` with `"Not stated"`.
- Imputes missing numeric values (including the 6 missing training annuities and
  missing `employment_days` for linear models) with training medians.
- Applies `log1p` to skewed monetary amounts and `StandardScaler` to numeric
  features for Logistic Regression only (`for_linear=True`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from sklearn.utils.validation import check_is_fitted

AMOUNT_COLUMNS: tuple[str, ...] = (
    "income_total",
    "loan_amount",
    "loan_annuity",
)

CAPPED_COLUMNS: tuple[str, ...] = (
    "income_total",
    "loan_amount",
    "loan_annuity",
    "loan_to_income_ratio",
    "payment_to_income_ratio",
)

OTHER_NUMERIC_COLUMNS: tuple[str, ...] = (
    "loan_to_income_ratio",
    "payment_to_income_ratio",
    "implied_loan_term",
    "employment_days",
)

BINARY_COLUMNS: tuple[str, ...] = (
    "owns_realty",
    "owns_car",
    "employment_days_missing",
)

CATEGORICAL_COLUMNS: tuple[str, ...] = (
    "income_type",
    "education_type",
    "housing_type",
    "occupation_type",
)


def _to_float_array(X: pd.DataFrame | np.ndarray) -> np.ndarray:
    """Convert boolean/integer indicator columns to float64 (top-level for pickling)."""
    return np.asarray(X, dtype=float)


class UpperPercentileCapper(BaseEstimator, TransformerMixin):
    """Winsorizes selected numeric columns at an upper percentile learned on training data.

    NaN values are ignored when computing percentiles and preserved unchanged during
    transform so downstream imputers handle missingness cleanly.
    """

    def __init__(
        self,
        columns: tuple[str, ...] = CAPPED_COLUMNS,
        percentile: float = 99.5,
    ) -> None:
        self.columns = columns
        self.percentile = percentile

    def fit(self, X: pd.DataFrame, y: object = None) -> UpperPercentileCapper:
        if not isinstance(X, pd.DataFrame):
            raise TypeError("UpperPercentileCapper expects a pandas DataFrame.")
        if not (0.0 < self.percentile <= 100.0):
            raise ValueError(f"percentile must be in (0, 100], got {self.percentile}.")

        missing = [c for c in self.columns if c not in X.columns]
        if missing:
            raise ValueError(f"UpperPercentileCapper missing required columns: {missing}")

        bounds: dict[str, float] = {}
        for col in self.columns:
            arr = pd.to_numeric(X[col], errors="raise").to_numpy(dtype=float)
            valid = arr[~np.isnan(arr)]
            if len(valid) == 0:
                raise ValueError(f"Column '{col}' has no non-null values to fit cap.")
            bounds[col] = float(np.percentile(valid, self.percentile))

        self.upper_bounds_ = bounds
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "upper_bounds_")
        if not isinstance(X, pd.DataFrame):
            raise TypeError("UpperPercentileCapper expects a pandas DataFrame.")

        out = X.copy()
        for col, cap in self.upper_bounds_.items():
            out[col] = pd.to_numeric(out[col], errors="raise").astype(float).clip(upper=cap)
        return out


class ApprovedCategoryGrouper(BaseEstimator, TransformerMixin):
    """Applies approved categorical grouping rules learned from training data.

    - `income_type`: categories with `< rare_income_min_count` training rows (and any
      unseen categories at inference time) map to `other_label` ("Other").
    - `education_type`: `"Academic degree"` merges into `"Higher education"`.
    - `occupation_type`: missing values (`None`/`NaN`) map to `"Not stated"`.
    - `housing_type`: preserved as-is (missing, if ever present, maps to `"Other"`).
    """

    def __init__(
        self,
        rare_income_min_count: int = 100,
        other_label: str = "Other",
        missing_occupation_label: str = "Not stated",
    ) -> None:
        self.rare_income_min_count = rare_income_min_count
        self.other_label = other_label
        self.missing_occupation_label = missing_occupation_label

    def fit(self, X: pd.DataFrame, y: object = None) -> ApprovedCategoryGrouper:
        if not isinstance(X, pd.DataFrame):
            raise TypeError("ApprovedCategoryGrouper expects a pandas DataFrame.")

        missing = [c for c in CATEGORICAL_COLUMNS if c not in X.columns]
        if missing:
            raise ValueError(f"ApprovedCategoryGrouper missing required columns: {missing}")

        counts = X["income_type"].dropna().astype(str).value_counts()
        self.frequent_income_types_ = frozenset(
            counts[counts >= self.rare_income_min_count].index.tolist()
        )
        self.rare_income_types_seen_ = frozenset(
            counts[counts < self.rare_income_min_count].index.tolist()
        )
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "frequent_income_types_")
        if not isinstance(X, pd.DataFrame):
            raise TypeError("ApprovedCategoryGrouper expects a pandas DataFrame.")

        out = X.copy()

        # 1. income_type: keep frequent training categories; rare & unseen -> "Other"
        inc = out["income_type"].where(out["income_type"].notna(), other=self.other_label).astype(str)
        out["income_type"] = inc.where(inc.isin(self.frequent_income_types_), other=self.other_label).astype(object)

        # 2. education_type: merge Academic degree -> Higher education
        edu = out["education_type"].where(out["education_type"].notna(), other=self.other_label).astype(str)
        out["education_type"] = edu.replace({"Academic degree": "Higher education"}).astype(object)

        # 3. housing_type: preserve original labels; guard against unexpected nulls
        hou = out["housing_type"].where(out["housing_type"].notna(), other=self.other_label).astype(str)
        out["housing_type"] = hou.astype(object)

        # 4. occupation_type: fill missing with "Not stated"
        occ = out["occupation_type"].where(
            out["occupation_type"].notna(), other=self.missing_occupation_label
        ).astype(str)
        out["occupation_type"] = occ.astype(object)

        return out


def build_preprocessor(
    *,
    for_linear: bool = True,
    impute_employment_days: bool = True,
    cap_percentile: float = 99.5,
    rare_income_min_count: int = 100,
) -> Pipeline:
    """Build the Phase 4 preprocessing pipeline.

    Args:
        for_linear: If True (Logistic Regression), applies `log1p` to skewed monetary
            amounts and `StandardScaler` to all continuous numeric features. If False
            (tree models), omits `log1p` and scaling.
        impute_employment_days: Whether to median-impute missing `employment_days`.
            Always True when `for_linear=True`.
        cap_percentile: Upper percentile for winsorizing amounts and ratios (default 99.5).
        rare_income_min_count: Minimum training count for `income_type` categories (default 100).

    Returns:
        Unfitted scikit-learn `Pipeline` ready to be fitted on `(X_train, y_train)` only.
    """
    if for_linear and not impute_employment_days:
        raise ValueError("Linear models require impute_employment_days=True.")

    binary_transformer = FunctionTransformer(_to_float_array, feature_names_out="one-to-one")
    categorical_transformer = OneHotEncoder(handle_unknown="ignore", sparse_output=False)

    if for_linear:
        amount_pipeline = Pipeline(
            steps=[
                ("impute", SimpleImputer(strategy="median")),
                ("log1p", FunctionTransformer(np.log1p, feature_names_out="one-to-one")),
                ("scale", StandardScaler()),
            ]
        )
        other_numeric_pipeline = Pipeline(
            steps=[
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
            ]
        )
        transformers = [
            ("amounts", amount_pipeline, list(AMOUNT_COLUMNS)),
            ("other_numeric", other_numeric_pipeline, list(OTHER_NUMERIC_COLUMNS)),
            ("binary", binary_transformer, list(BINARY_COLUMNS)),
            ("categorical", categorical_transformer, list(CATEGORICAL_COLUMNS)),
        ]
    else:
        if impute_employment_days:
            imputed_cols = list(AMOUNT_COLUMNS) + list(OTHER_NUMERIC_COLUMNS)
            transformers = [
                ("numeric", SimpleImputer(strategy="median"), imputed_cols),
                ("binary", binary_transformer, list(BINARY_COLUMNS)),
                ("categorical", categorical_transformer, list(CATEGORICAL_COLUMNS)),
            ]
        else:
            imputed_cols = list(AMOUNT_COLUMNS) + [
                "loan_to_income_ratio",
                "payment_to_income_ratio",
                "implied_loan_term",
            ]
            transformers = [
                ("numeric_imputed", SimpleImputer(strategy="median"), imputed_cols),
                ("employment_raw", "passthrough", ["employment_days"]),
                ("binary", binary_transformer, list(BINARY_COLUMNS)),
                ("categorical", categorical_transformer, list(CATEGORICAL_COLUMNS)),
            ]

    column_transformer = ColumnTransformer(
        transformers=transformers,
        remainder="drop",
        verbose_feature_names_out=True,
    )

    return Pipeline(
        steps=[
            ("cap_outliers", UpperPercentileCapper(columns=CAPPED_COLUMNS, percentile=cap_percentile)),
            ("group_categories", ApprovedCategoryGrouper(rare_income_min_count=rare_income_min_count)),
            ("column_transform", column_transformer),
        ]
    )
