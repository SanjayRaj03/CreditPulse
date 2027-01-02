"""Tests for versioned Joblib artifact loading, SHA-256 verification, reload parity, and SHAP."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.features.builder import MODEL_FEATURE_COLUMNS, AppProfileInput, build_features_for_profile
from ml.inference.predictor import (
    CreditRiskPredictor,
    compute_file_sha256,
    load_verified_bundle,
)

RELEASE_ARTIFACT_DIR = Path("ml/artifacts/v1.0.0")


def _sample_profiles() -> list[AppProfileInput]:
    return [
        AppProfileInput(
            income_total=150_000.0,
            loan_amount=540_000.0,
            loan_annuity=27_000.0,
            income_type="Working",
            education_type="Secondary / secondary special",
            housing_type="House / apartment",
            owns_realty=True,
            owns_car=False,
            occupation_type="Laborers",
            employment_start_date=date(2023, 6, 1),
            no_employment_date=False,
        ),
        AppProfileInput(
            income_total=95_000.0,
            loan_amount=225_000.0,
            loan_annuity=14_500.0,
            income_type="Pensioner",
            education_type="Higher education",
            housing_type="House / apartment",
            owns_realty=True,
            owns_car=True,
            occupation_type=None,
            employment_start_date=None,
            no_employment_date=True,
        ),
        AppProfileInput(
            income_total=320_000.0,
            loan_amount=1_200_000.0,
            loan_annuity=52_000.0,
            income_type="Commercial associate",
            education_type="Academic degree",
            housing_type="Rented apartment",
            owns_realty=False,
            owns_car=True,
            occupation_type="Managers",
            employment_start_date=date(2027, 1, 2),
            no_employment_date=False,
        ),
    ]


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0/model_bundle.joblib not generated",
)
def test_release_artifact_metadata_and_sha256_verified() -> None:
    meta_path = RELEASE_ARTIFACT_DIR / "metadata.json"
    sha_path = RELEASE_ARTIFACT_DIR / "model_bundle.joblib.sha256"
    bundle_path = RELEASE_ARTIFACT_DIR / "model_bundle.joblib"

    assert meta_path.is_file()
    assert sha_path.is_file()

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    actual_sha = compute_file_sha256(bundle_path)
    assert meta["artifact_sha256"] == actual_sha
    assert sha_path.read_text(encoding="utf-8").startswith(actual_sha)

    assert meta["version_label"] == "v1.0.0"
    assert meta["model_type"] == "HistGradientBoostingClassifier"
    assert meta["calibration_method"] == "sigmoid"
    assert meta["shap_unit"] == "log-odds (raw decision_function)"
    assert meta["feature_list"] == list(MODEL_FEATURE_COLUMNS)
    assert meta["recommended_thresholds"] == {"threshold_medium": 0.08, "threshold_high": 0.15}
    assert "xgboost" not in meta["runtime_library_versions"]


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0/model_bundle.joblib not generated",
)
def test_reloaded_artifact_gives_identical_predictions_and_valid_shap() -> None:
    assess_date = date(2027, 1, 2)
    bundle_a, meta_a = load_verified_bundle(RELEASE_ARTIFACT_DIR)
    predictor_a = CreditRiskPredictor(bundle_a, meta_a)

    # Independent second reload from disk
    predictor_b = CreditRiskPredictor.from_artifact_dir(
        RELEASE_ARTIFACT_DIR, expected_sha256=meta_a["artifact_sha256"]
    )

    for profile in _sample_profiles():
        row_df = build_features_for_profile(profile, assessment_date_utc=assess_date)

        # Direct batch vs reloaded single prediction parity
        batch_prob = float(bundle_a.predict_calibrated_proba(row_df)[0])
        res_a = predictor_a.predict_single_with_explanation(row_df)
        res_b = predictor_b.predict_single_with_explanation(row_df)

        assert res_a.calibrated_probability == pytest.approx(batch_prob, rel=0.0, abs=1e-15)
        assert res_a.calibrated_probability == res_b.calibrated_probability
        assert res_a.raw_score == res_b.raw_score
        assert 0.0 <= res_a.calibrated_probability <= 1.0

        # SHAP completeness, ordering, and float64 additivity check
        assert len(res_a.contributions) == 14
        assert {c.feature_name for c in res_a.contributions} == set(MODEL_FEATURE_COLUMNS)
        assert [c.rank_by_impact for c in res_a.contributions] == list(range(1, 15))
        assert [c.feature_name for c in res_a.contributions] == [
            c.feature_name for c in res_b.contributions
        ]

        shap_sum = sum(c.shap_value for c in res_a.contributions)
        assert res_a.shap_base_value + shap_sum == pytest.approx(res_a.raw_score, abs=1e-10)


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0/model_bundle.joblib not generated",
)
def test_tampered_artifact_is_rejected_before_joblib_load(tmp_path: Path) -> None:
    """Modifying even one byte of the Joblib file must cause SHA-256 verification to fail."""
    copy_dir = tmp_path / "v1.0.0"
    shutil.copytree(RELEASE_ARTIFACT_DIR, copy_dir)

    bundle_copy = copy_dir / "model_bundle.joblib"
    with bundle_copy.open("ab") as fh:
        fh.write(b"\x00")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_verified_bundle(copy_dir)


@pytest.mark.skipif(
    not (RELEASE_ARTIFACT_DIR / "model_bundle.joblib").is_file(),
    reason="Release artifact ml/artifacts/v1.0.0/model_bundle.joblib not generated",
)
def test_wrong_expected_db_hash_is_rejected() -> None:
    wrong_hash = "0" * 64
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_verified_bundle(RELEASE_ARTIFACT_DIR, expected_sha256=wrong_hash)
