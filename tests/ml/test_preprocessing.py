"""Tests for Phase 4 preprocessing pipeline: leakage, unseen categories, and capping."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from ml.features.builder import AppProfileInput, build_features_df, build_features_for_profile
from ml.preprocessing.pipeline import (
    CAPPED_COLUMNS,
    ApprovedCategoryGrouper,
    UpperPercentileCapper,
    build_preprocessor,
)


def _make_feature_df(n: int = 300, seed: int = 42) -> pd.DataFrame:
    """Create a synthetic Stage-1 feature DataFrame with controlled distributions."""
    rng = np.random.default_rng(seed)
    assess_date = date(2027, 1, 2)

    if n >= 120:
        income_types = ["Working"] * (n - 115) + ["Pensioner"] * 105 + ["Student"] * 6 + ["Maternity leave"] * 4
        education_types = ["Secondary / secondary special"] * (n - 10) + ["Academic degree"] * 10
        housing_types = ["House / apartment"] * (n - 20) + ["Rented apartment"] * 20
        occupations = ["Laborers"] * (n - 30) + ["Accountants"] * 20 + [None] * 10
    else:
        income_types = ["Working"] * n
        education_types = ["Secondary / secondary special"] * n
        housing_types = ["House / apartment"] * n
        occupations = ["Laborers"] * n

    incomes = rng.uniform(50_000, 300_000, size=n)
    loans = rng.uniform(100_000, 800_000, size=n)
    annuities = rng.uniform(8_000, 40_000, size=n)
    annuities[0] = np.nan  # include a missing annuity

    no_emp = [inc == "Pensioner" for inc in income_types]
    start_dates = [
        None if flag else assess_date - timedelta(days=int(d))
        for flag, d in zip(no_emp, rng.integers(10, 4000, size=n))
    ]

    app_df = pd.DataFrame(
        {
            "income_total": incomes,
            "loan_amount": loans,
            "loan_annuity": annuities,
            "income_type": income_types,
            "education_type": education_types,
            "housing_type": housing_types,
            "owns_realty": rng.choice([True, False], size=n),
            "owns_car": rng.choice([True, False], size=n),
            "occupation_type": occupations,
            "employment_start_date": start_dates,
            "no_employment_date": no_emp,
        }
    )
    return build_features_df(app_df, assessment_date=assess_date, allow_missing_annuity=True)


def test_capping_uses_training_99_5_percentile_without_dropping_rows() -> None:
    train_df = _make_feature_df(n=400, seed=1)
    # Inject one extreme income outlier into train
    train_df.loc[train_df.index[-1], "income_total"] = 117_000_000.0

    capper = UpperPercentileCapper(columns=CAPPED_COLUMNS, percentile=99.5)
    capper.fit(train_df)

    expected_cap = float(np.percentile(train_df["income_total"].to_numpy(dtype=float), 99.5))
    assert capper.upper_bounds_["income_total"] == pytest.approx(expected_cap)
    assert expected_cap < 1_000_000.0  # 117M outlier is strictly above the 99.5th percentile

    # Transform train and an even more extreme validation row
    val_df = _make_feature_df(n=10, seed=2)
    val_df.loc[val_df.index[0], "income_total"] = 500_000_000.0
    val_df.loc[val_df.index[0], "loan_to_income_ratio"] = 999.0

    capped_train = capper.transform(train_df)
    capped_val = capper.transform(val_df)

    assert len(capped_train) == len(train_df)  # no rows dropped
    assert len(capped_val) == len(val_df)
    assert capped_train["income_total"].max() <= expected_cap + 1e-9
    assert capped_val.loc[val_df.index[0], "income_total"] == pytest.approx(expected_cap)
    assert capped_val.loc[val_df.index[0], "loan_to_income_ratio"] == pytest.approx(
        capper.upper_bounds_["loan_to_income_ratio"]
    )
    # Input DataFrame was not mutated
    assert val_df.loc[val_df.index[0], "income_total"] == 500_000_000.0


def test_ratios_are_computed_from_raw_values_before_capping() -> None:
    """High-income borrower with proportional loan must keep true raw ratio before capping."""
    train_df = _make_feature_df(n=300, seed=10)
    capper = UpperPercentileCapper(columns=CAPPED_COLUMNS, percentile=99.5).fit(train_df)

    # Borrower with income=10M and loan=20M -> raw loan_to_income_ratio = 2.0 (normal!)
    profile = AppProfileInput(
        income_total=10_000_000.0,
        loan_amount=20_000_000.0,
        loan_annuity=1_000_000.0,
        income_type="Working",
        education_type="Higher education",
        housing_type="House / apartment",
        owns_realty=True,
        owns_car=True,
        occupation_type="Managers",
        employment_start_date=date(2024, 1, 1),
        no_employment_date=False,
    )
    stage1 = build_features_for_profile(profile, assessment_date_utc=date(2027, 1, 2))
    assert stage1.loc[0, "loan_to_income_ratio"] == pytest.approx(2.0)

    capped = capper.transform(stage1)
    # Income and loan are capped, but the ratio computed first stays 2.0 (below ratio cap)
    assert capped.loc[0, "income_total"] < 10_000_000.0
    assert capped.loc[0, "loan_amount"] < 20_000_000.0
    assert capped.loc[0, "loan_to_income_ratio"] == pytest.approx(2.0)


def test_rare_category_grouping_education_merge_and_unseen_categories() -> None:
    train_df = _make_feature_df(n=300, seed=3)

    grouper = ApprovedCategoryGrouper(rare_income_min_count=100).fit(train_df)
    assert "Working" in grouper.frequent_income_types_
    assert "Pensioner" in grouper.frequent_income_types_
    assert "Student" in grouper.rare_income_types_seen_
    assert "Maternity leave" in grouper.rare_income_types_seen_

    # Create validation rows containing rare, merged, missing, and completely unseen categories
    unseen_df = _make_feature_df(n=3, seed=4)
    unseen_df.loc[0, "income_type"] = "BrandNewIncomeType"
    unseen_df.loc[0, "education_type"] = "Academic degree"
    unseen_df.loc[0, "housing_type"] = "BrandNewHousing"
    unseen_df.loc[0, "occupation_type"] = None

    unseen_df.loc[1, "income_type"] = "Student"
    unseen_df.loc[1, "education_type"] = "BrandNewEducation"
    unseen_df.loc[1, "occupation_type"] = "BrandNewOccupation"

    grouped = grouper.transform(unseen_df)
    assert grouped.loc[0, "income_type"] == "Other"
    assert grouped.loc[1, "income_type"] == "Other"
    assert grouped.loc[0, "education_type"] == "Higher education"
    assert grouped.loc[0, "occupation_type"] == "Not stated"

    # Full preprocessing pipeline must transform unseen categories cleanly without NaNs or errors
    pipe = build_preprocessor(for_linear=True, rare_income_min_count=100).fit(train_df)
    transformed = pipe.transform(unseen_df)
    assert transformed.shape[0] == 3
    assert np.isfinite(transformed).all()


def test_no_data_leakage_validation_cannot_affect_fitted_parameters() -> None:
    """Fitting on train only must yield identical learned parameters and outputs
    regardless of extreme values or new categories in validation data."""
    train_df = _make_feature_df(n=300, seed=7)
    val_clean = _make_feature_df(n=50, seed=8)

    # Create a wildly distorted validation set with extreme values and unseen categories
    val_extreme = val_clean.copy()
    val_extreme["income_total"] = 999_999_999.0
    val_extreme["loan_annuity"] = 500_000_000.0
    val_extreme["income_type"] = "UnseenCategory"

    pipe_a = build_preprocessor(for_linear=True, rare_income_min_count=100).fit(train_df)
    pipe_b = build_preprocessor(for_linear=True, rare_income_min_count=100).fit(train_df)

    # Transforming extreme validation data must NOT mutate pipe_a's fitted parameters
    _ = pipe_a.transform(val_extreme)

    out_a = pipe_a.transform(val_clean)
    out_b = pipe_b.transform(val_clean)
    np.testing.assert_allclose(out_a, out_b, rtol=0, atol=0)

    # Compare against an intentionally leaked fit (train + extreme val) to verify our test detects leakage
    leaked_pipe = build_preprocessor(for_linear=True, rare_income_min_count=100).fit(
        pd.concat([train_df, val_extreme], ignore_index=True)
    )
    assert (
        leaked_pipe.named_steps["cap_outliers"].upper_bounds_["income_total"]
        > pipe_a.named_steps["cap_outliers"].upper_bounds_["income_total"] * 10
    )


def test_log1p_and_scaling_applied_only_for_linear_mode() -> None:
    train_df = _make_feature_df(n=300, seed=11)

    linear_pipe = build_preprocessor(for_linear=True, rare_income_min_count=100).fit(train_df)
    tree_pipe = build_preprocessor(for_linear=False, rare_income_min_count=100).fit(train_df)

    linear_out = linear_pipe.transform(train_df)
    tree_out = tree_pipe.transform(train_df)

    # Linear output's first column (scaled log1p income_total) has mean ~0, std ~1
    assert abs(float(linear_out[:, 0].mean())) < 1e-6
    assert abs(float(linear_out[:, 0].std()) - 1.0) < 1e-6

    # Tree output's first column (capped raw income_total) stays on raw scale (> 10,000)
    assert float(tree_out[:, 0].mean()) > 10_000.0
