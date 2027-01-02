"""Unit tests for Phase 4 Batch 2 model comparison and SHAP aggregation/additivity."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
import shap
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from ml.explainability.shap_utils import (
    aggregate_shap_to_original_features,
    map_encoded_feature_to_canonical,
)
from ml.features.builder import MODEL_FEATURE_COLUMNS, build_features_df
from ml.preprocessing.pipeline import build_preprocessor
from ml.training.compare_models import build_candidate_specs, verify_shap_on_sample


def _make_synthetic_dataset(n: int = 320, seed: int = 42) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    assess_date = date(2027, 1, 2)

    income_types = ["Working"] * (n - 115) + ["Pensioner"] * 105 + ["Student"] * 6 + ["Maternity leave"] * 4
    education_types = ["Secondary / secondary special"] * (n - 40) + ["Higher education"] * 30 + ["Academic degree"] * 10
    housing_types = ["House / apartment"] * (n - 30) + ["Rented apartment"] * 30
    occupations = ["Laborers"] * (n - 40) + ["Accountants"] * 25 + [None] * 15

    incomes = rng.uniform(50_000, 300_000, size=n)
    loans = rng.uniform(100_000, 800_000, size=n)
    annuities = rng.uniform(8_000, 40_000, size=n)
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
    X = build_features_df(app_df, assessment_date=assess_date, allow_missing_annuity=True)
    # Create a non-trivial binary target with ~15% positives
    prob = 1.0 / (1.0 + np.exp(-(1.2 * (loans / incomes - 3.5) - 1.8)))
    y = (rng.uniform(size=n) < prob).astype(int)
    return X, y


def test_map_encoded_feature_to_canonical_covers_all_patterns() -> None:
    assert map_encoded_feature_to_canonical("amounts__income_total") == "income_total"
    assert map_encoded_feature_to_canonical("other_numeric__employment_days") == "employment_days"
    assert map_encoded_feature_to_canonical("employment_raw__employment_days") == "employment_days"
    assert map_encoded_feature_to_canonical("binary__employment_days_missing") == "employment_days_missing"
    assert map_encoded_feature_to_canonical("categorical__income_type_Working") == "income_type"
    assert map_encoded_feature_to_canonical("categorical__occupation_type_High skill tech staff") == "occupation_type"

    with pytest.raises(ValueError, match="Could not map"):
        map_encoded_feature_to_canonical("categorical__unknown_col_val")


def test_aggregate_shap_preserves_exact_row_sums() -> None:
    enc_names = [
        "numeric__income_total",
        "numeric__loan_amount",
        "binary__owns_car",
        "categorical__income_type_Working",
        "categorical__income_type_Pensioner",
        "categorical__occupation_type_Laborers",
        "categorical__occupation_type_Not stated",
    ]
    shap_vals = np.array(
        [
            [0.10, -0.20, 0.05, 0.15, -0.05, 0.30, -0.10],
            [-0.40, 0.25, -0.02, -0.10, 0.20, 0.00, 0.07],
        ]
    )

    grouped = aggregate_shap_to_original_features(shap_vals, enc_names)
    assert list(grouped.columns) == list(MODEL_FEATURE_COLUMNS)
    assert grouped.loc[0, "income_type"] == pytest.approx(0.10)
    assert grouped.loc[0, "occupation_type"] == pytest.approx(0.20)
    assert grouped.loc[0, "housing_type"] == pytest.approx(0.0)
    np.testing.assert_allclose(grouped.sum(axis=1).to_numpy(), shap_vals.sum(axis=1), atol=1e-12)


def test_candidate_specs_wrap_preprocessing_inside_pipeline() -> None:
    specs = build_candidate_specs()
    assert len(specs) == 5
    for _, pipe, grid in specs:
        assert isinstance(pipe, Pipeline)
        assert "preprocessor" in pipe.named_steps
        assert "classifier" in pipe.named_steps
        assert len(grid) >= 1


@pytest.mark.parametrize(
    "model_name,clf,impute_emp",
    [
        (
            "XGBoost",
            XGBClassifier(n_estimators=15, max_depth=3, tree_method="hist", eval_metric="logloss", random_state=42),
            False,
        ),
        (
            "HistGradientBoosting",
            HistGradientBoostingClassifier(max_iter=15, max_leaf_nodes=15, random_state=42),
            False,
        ),
        (
            "RandomForest",
            RandomForestClassifier(n_estimators=15, max_depth=4, random_state=42),
            True,
        ),
    ],
)
def test_shap_additivity_in_each_tree_model_unit(
    model_name: str, clf: object, impute_emp: bool
) -> None:
    """Verify SHAP base_value + sum(shap) matches each tree model's own raw output unit."""
    X, y = _make_synthetic_dataset(n=260, seed=99)
    pipe = Pipeline(
        steps=[
            ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=impute_emp)),
            ("classifier", clf),
        ]
    )
    pipe.fit(X.iloc[:200], y[:200])

    report = verify_shap_on_sample(model_name, pipe, X.iloc[200:230])
    assert report["max_additivity_error"] < 1e-4
    assert report["max_grouping_error"] < 1e-10
