"""Safe artifact loader (SHA-256 verified) and in-process SHAP predictor for CreditPulse.

Matches SYSTEM_ARCHITECTURE.md and ML_ARCHITECTURE.md:
- Computes and verifies SHA-256 BEFORE calling joblib.load().
- Loads only versioned artifacts created by our own offline pipeline.
- Returns calibrated probability, raw score, and per-original-feature SHAP contributions
  without mapping risk categories (the backend Service layer maps thresholds from the DB).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap

from ml.explainability.shap_utils import aggregate_shap_to_original_features
from ml.inference.bundle import CreditRiskModelBundle


@dataclass(frozen=True)
class FeatureContribution:
    feature_name: str
    shap_value: float
    rank_by_impact: int
    direction: str  # "raises_risk", "lowers_risk", or "neutral"


@dataclass(frozen=True)
class PredictionExplanationResult:
    version_label: str
    calibrated_probability: float
    raw_score: float
    shap_base_value: float
    shap_unit: str
    contributions: tuple[FeatureContribution, ...]


def compute_file_sha256(file_path: Path | str) -> str:
    """Compute the lowercase hex SHA-256 digest of a file using streaming reads."""
    hasher = hashlib.sha256()
    with Path(file_path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def load_verified_bundle(
    artifact_dir: Path | str,
    expected_sha256: str | None = None,
) -> tuple[CreditRiskModelBundle, dict[str, Any]]:
    """Verify SHA-256 digest before loading the Joblib model bundle.

    Args:
        artifact_dir: Directory containing `metadata.json` and `model_bundle.joblib`.
        expected_sha256: Optional authoritative SHA-256 (e.g., from PostgreSQL
            `model_versions.artifact_sha256`). If None, reads from `metadata.json`.

    Raises:
        FileNotFoundError: If metadata or Joblib artifact is missing.
        ValueError: If SHA-256 verification fails or loaded object has unexpected type.
    """
    dir_path = Path(artifact_dir)
    meta_path = dir_path / "metadata.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Model metadata not found at '{meta_path}'.")

    metadata: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
    artifact_filename = metadata.get("artifact_filename", "model_bundle.joblib")
    bundle_path = dir_path / artifact_filename
    if not bundle_path.is_file():
        raise FileNotFoundError(f"Model artifact not found at '{bundle_path}'.")

    target_hash = (expected_sha256 or metadata.get("artifact_sha256", "")).strip().lower()
    if not target_hash:
        raise ValueError("Missing expected SHA-256 hash for model artifact verification.")

    actual_hash = compute_file_sha256(bundle_path)
    if actual_hash != target_hash:
        raise ValueError(
            f"SHA-256 mismatch for '{bundle_path}': expected {target_hash}, got {actual_hash}. "
            "Refusing to load potentially tampered or corrupted Joblib artifact."
        )

    # Also cross-check metadata hash if an external DB hash was provided
    meta_hash = str(metadata.get("artifact_sha256", "")).strip().lower()
    if expected_sha256 is not None and meta_hash and meta_hash != target_hash:
        raise ValueError(
            f"Metadata SHA-256 ({meta_hash}) does not match expected hash ({target_hash})."
        )

    bundle = joblib.load(bundle_path)
    if not isinstance(bundle, CreditRiskModelBundle):
        raise ValueError(f"Loaded artifact has unexpected type: {type(bundle).__name__}")

    return bundle, metadata


class CreditRiskPredictor:
    """In-process predictor loaded once at API startup from a verified artifact."""

    def __init__(self, bundle: CreditRiskModelBundle, metadata: dict[str, Any]) -> None:
        self.bundle = bundle
        self.metadata = metadata
        clf = bundle.pipeline.named_steps["classifier"]
        self._explainer = shap.TreeExplainer(clf)
        self._encoded_feature_names = (
            bundle.pipeline.named_steps["preprocessor"]
            .named_steps["column_transform"]
            .get_feature_names_out()
        )
        self._base_value = float(np.asarray(self._explainer.expected_value).ravel()[0])

    @classmethod
    def from_artifact_dir(
        cls,
        artifact_dir: Path | str,
        expected_sha256: str | None = None,
    ) -> CreditRiskPredictor:
        bundle, metadata = load_verified_bundle(artifact_dir, expected_sha256=expected_sha256)
        return cls(bundle=bundle, metadata=metadata)

    def predict_single_with_explanation(
        self,
        features_row_df: pd.DataFrame,
    ) -> PredictionExplanationResult:
        """Score a single Stage-1 feature row and return calibrated prob + 14 canonical SHAP values."""
        if len(features_row_df) != 1:
            raise ValueError(f"Expected exactly 1 row for single prediction, got {len(features_row_df)}.")

        X_trans = self.bundle.transform_features(features_row_df)
        raw_score = float(
            self.bundle.pipeline.named_steps["classifier"].decision_function(X_trans)[0]
        )
        calibrated_prob = float(self.bundle.calibrator.predict_proba(np.array([raw_score]))[0])

        raw_shap = np.asarray(self._explainer.shap_values(X_trans), dtype=float)
        if raw_shap.ndim == 1:
            raw_shap = raw_shap.reshape(1, -1)

        grouped = aggregate_shap_to_original_features(raw_shap, self._encoded_feature_names)
        row_series = grouped.iloc[0]

        # Sort by descending absolute impact (deterministic tie-break by feature name)
        ordered_items = sorted(
            ((str(feat), float(val)) for feat, val in row_series.items()),
            key=lambda kv: (-abs(kv[1]), kv[0]),
        )
        contributions = tuple(
            FeatureContribution(
                feature_name=feat,
                shap_value=val,
                rank_by_impact=rank,
                direction=(
                    "raises_risk" if val > 0.0 else ("lowers_risk" if val < 0.0 else "neutral")
                ),
            )
            for rank, (feat, val) in enumerate(ordered_items, start=1)
        )

        return PredictionExplanationResult(
            version_label=self.bundle.version_label,
            calibrated_probability=calibrated_prob,
            raw_score=raw_score,
            shap_base_value=self._base_value,
            shap_unit=self.bundle.shap_unit,
            contributions=contributions,
        )
