"""Unit and parity tests for the shared feature module (ml.features.builder)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from ml.data.loader import DEFAULT_RAW_DATA_PATH, load_and_split_cash_loans
from ml.features.builder import (
    DAYS_EMPLOYED_PLACEHOLDER,
    MODEL_FEATURE_COLUMNS,
    AppProfileInput,
    build_features_df,
    build_features_for_profile,
    build_features_from_dataset,
    map_dataset_to_app_format,
)


def _sample_raw_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "AMT_INCOME_TOTAL": 180_000.0,
        "AMT_CREDIT": 540_000.0,
        "AMT_ANNUITY": 27_000.0,
        "NAME_INCOME_TYPE": "Working",
        "NAME_EDUCATION_TYPE": "Higher education",
        "NAME_HOUSING_TYPE": "House / apartment",
        "FLAG_OWN_REALTY": "Y",
        "FLAG_OWN_CAR": "N",
        "OCCUPATION_TYPE": "Accountants",
        "DAYS_EMPLOYED": -1000,
    }
    row.update(overrides)
    return row


def _sample_app_profile(**overrides: object) -> AppProfileInput:
    kwargs: dict[str, object] = {
        "income_total": 180_000.0,
        "loan_amount": 540_000.0,
        "loan_annuity": 27_000.0,
        "income_type": "Working",
        "education_type": "Higher education",
        "housing_type": "House / apartment",
        "owns_realty": True,
        "owns_car": False,
        "occupation_type": "Accountants",
        "employment_start_date": date(2027, 1, 2) - timedelta(days=1000),
        "no_employment_date": False,
    }
    kwargs.update(overrides)
    return AppProfileInput(**kwargs)  # type: ignore[arg-type]


def test_placeholder_365243_maps_to_missing_and_indicator() -> None:
    raw = pd.DataFrame([_sample_raw_row(NAME_INCOME_TYPE="Pensioner", DAYS_EMPLOYED=DAYS_EMPLOYED_PLACEHOLDER)])
    app_df = map_dataset_to_app_format(raw)

    assert bool(app_df.loc[0, "no_employment_date"]) is True
    assert app_df.loc[0, "employment_start_date"] is None

    feats = build_features_from_dataset(raw)
    assert list(feats.columns) == list(MODEL_FEATURE_COLUMNS)
    assert pd.isna(feats.loc[0, "employment_days"])
    assert feats.loc[0, "employment_days_missing"] == 1


def test_zero_employment_days_is_valid_boundary() -> None:
    raw = pd.DataFrame([_sample_raw_row(DAYS_EMPLOYED=0)])
    feats_ds = build_features_from_dataset(raw)

    assert feats_ds.loc[0, "employment_days"] == 0.0
    assert feats_ds.loc[0, "employment_days_missing"] == 0

    assess_date = date(2027, 1, 2)
    profile = _sample_app_profile(employment_start_date=assess_date, no_employment_date=False)
    feats_app = build_features_for_profile(profile, assessment_date_utc=assess_date)

    assert feats_app.loc[0, "employment_days"] == 0.0
    assert feats_app.loc[0, "employment_days_missing"] == 0


def test_missing_annuity_allowed_for_dataset_but_rejected_for_live_profile() -> None:
    raw = pd.DataFrame([_sample_raw_row(AMT_ANNUITY=np.nan)])
    feats = build_features_from_dataset(raw)

    assert pd.isna(feats.loc[0, "loan_annuity"])
    assert feats.loc[0, "loan_to_income_ratio"] == pytest.approx(3.0)
    assert pd.isna(feats.loc[0, "payment_to_income_ratio"])
    assert pd.isna(feats.loc[0, "implied_loan_term"])

    profile = _sample_app_profile(loan_annuity=None)
    with pytest.raises(ValueError, match="loan_annuity"):
        build_features_for_profile(profile, assessment_date_utc=date(2027, 1, 2))


def test_missing_occupation_is_preserved_as_none() -> None:
    raw = pd.DataFrame([_sample_raw_row(OCCUPATION_TYPE=np.nan)])
    feats_ds = build_features_from_dataset(raw)
    assert feats_ds.loc[0, "occupation_type"] is None

    profile = _sample_app_profile(occupation_type=None)
    feats_app = build_features_for_profile(profile, assessment_date_utc=date(2027, 1, 2))
    assert feats_app.loc[0, "occupation_type"] is None


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("income_total", 0.0),
        ("income_total", -50_000.0),
        ("income_total", np.nan),
        ("income_total", np.inf),
        ("loan_amount", 0.0),
        ("loan_amount", -100_000.0),
        ("loan_annuity", 0.0),
        ("loan_annuity", -1_000.0),
    ],
)
def test_invalid_amounts_raise_value_error(field: str, bad_value: float) -> None:
    profile = _sample_app_profile(**{field: bad_value})
    with pytest.raises(ValueError, match=field):
        build_features_for_profile(profile, assessment_date_utc=date(2027, 1, 2))


def test_employment_xor_and_future_date_validation() -> None:
    assess_date = date(2027, 1, 2)

    # Both set -> invalid
    both = _sample_app_profile(employment_start_date=date(2025, 1, 1), no_employment_date=True)
    with pytest.raises(ValueError, match="cannot both be set"):
        build_features_for_profile(both, assessment_date_utc=assess_date)

    # Neither set -> invalid
    neither = _sample_app_profile(employment_start_date=None, no_employment_date=False)
    with pytest.raises(ValueError, match="either 'employment_start_date'"):
        build_features_for_profile(neither, assessment_date_utc=assess_date)

    # Future employment start date -> invalid
    future = _sample_app_profile(employment_start_date=date(2027, 1, 3), no_employment_date=False)
    with pytest.raises(ValueError, match="cannot be after assessment_date"):
        build_features_for_profile(future, assessment_date_utc=assess_date)

    # Unexpected positive DAYS_EMPLOYED (not 365243) -> invalid
    bad_raw = pd.DataFrame([_sample_raw_row(DAYS_EMPLOYED=50)])
    with pytest.raises(ValueError, match="unexpected positive values"):
        map_dataset_to_app_format(bad_raw)


def test_parity_between_dataset_input_and_app_input() -> None:
    """Dataset path and live app path must produce identical 14-column features."""
    assess_date = date(2027, 1, 2)

    raw_rows = pd.DataFrame(
        [
            _sample_raw_row(
                AMT_INCOME_TOTAL=150_000.0,
                AMT_CREDIT=600_000.0,
                AMT_ANNUITY=30_000.0,
                DAYS_EMPLOYED=-1461,
                OCCUPATION_TYPE="Drivers",
                FLAG_OWN_REALTY="N",
                FLAG_OWN_CAR="Y",
            ),
            _sample_raw_row(
                AMT_INCOME_TOTAL=90_000.0,
                AMT_CREDIT=180_000.0,
                AMT_ANNUITY=12_000.0,
                NAME_INCOME_TYPE="Pensioner",
                DAYS_EMPLOYED=DAYS_EMPLOYED_PLACEHOLDER,
                OCCUPATION_TYPE=np.nan,
                FLAG_OWN_REALTY="Y",
                FLAG_OWN_CAR="N",
            ),
            _sample_raw_row(
                AMT_INCOME_TOTAL=240_000.0,
                AMT_CREDIT=480_000.0,
                AMT_ANNUITY=24_000.0,
                DAYS_EMPLOYED=0,
                OCCUPATION_TYPE="Managers",
                FLAG_OWN_REALTY="Y",
                FLAG_OWN_CAR="Y",
            ),
        ]
    )

    app_profiles = [
        AppProfileInput(
            income_total=150_000.0,
            loan_amount=600_000.0,
            loan_annuity=30_000.0,
            income_type="Working",
            education_type="Higher education",
            housing_type="House / apartment",
            owns_realty=False,
            owns_car=True,
            occupation_type="Drivers",
            employment_start_date=assess_date - timedelta(days=1461),
            no_employment_date=False,
        ),
        AppProfileInput(
            income_total=90_000.0,
            loan_amount=180_000.0,
            loan_annuity=12_000.0,
            income_type="Pensioner",
            education_type="Higher education",
            housing_type="House / apartment",
            owns_realty=True,
            owns_car=False,
            occupation_type=None,
            employment_start_date=None,
            no_employment_date=True,
        ),
        AppProfileInput(
            income_total=240_000.0,
            loan_amount=480_000.0,
            loan_annuity=24_000.0,
            income_type="Working",
            education_type="Higher education",
            housing_type="House / apartment",
            owns_realty=True,
            owns_car=True,
            occupation_type="Managers",
            employment_start_date=assess_date,
            no_employment_date=False,
        ),
    ]

    ds_features = build_features_from_dataset(raw_rows)
    app_features = pd.concat(
        [build_features_for_profile(p, assessment_date_utc=assess_date) for p in app_profiles],
        ignore_index=True,
    )

    pd.testing.assert_frame_equal(ds_features, app_features, check_exact=False, rtol=1e-12, atol=1e-12)


@pytest.mark.skipif(
    not DEFAULT_RAW_DATA_PATH.is_file(),
    reason="Raw dataset data/raw/application_train.csv not present",
)
def test_training_split_sample_builds_cleanly_without_touching_test() -> None:
    """Smoke check on a sample of the training split only (never touches test)."""
    split = load_and_split_cash_loans(DEFAULT_RAW_DATA_PATH, random_state=42)
    sample = split.train.head(500)

    mapped = map_dataset_to_app_format(sample)
    feats_via_map = build_features_df(mapped, assessment_date=date(2020, 1, 1), allow_missing_annuity=True)
    feats_direct = build_features_from_dataset(sample)

    assert list(feats_direct.columns) == list(MODEL_FEATURE_COLUMNS)
    assert len(feats_direct) == 500
    pd.testing.assert_frame_equal(feats_via_map, feats_direct)
