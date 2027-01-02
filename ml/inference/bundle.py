"""Model artifact bundle definition (picklable with Joblib, zero XGBoost dependency)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

from ml.evaluation.calibration import SigmoidScoreCalibrator
from ml.features.builder import MODEL_FEATURE_COLUMNS


@dataclass(frozen=True)
class CreditRiskModelBundle:
    """Versioned runtime artifact combining preprocessing, HGB model, and sigmoid calibrator.

    Serialized once as a single Joblib file per version (see ML_ARCHITECTURE.md section 9).
    Contains only standard scikit-learn / NumPy / pandas / ml.* objects (no xgboost).
    """

    version_label: str
    pipeline: Pipeline
    calibrator: SigmoidScoreCalibrator
    feature_columns: tuple[str, ...] = MODEL_FEATURE_COLUMNS
    shap_unit: str = "log-odds (raw decision_function)"

    def transform_features(self, features_df: pd.DataFrame) -> np.ndarray:
        """Apply the fitted preprocessing pipeline to Stage-1 canonical features."""
        ordered = features_df[list(self.feature_columns)]
        return self.pipeline.named_steps["preprocessor"].transform(ordered)

    def predict_raw_scores(self, features_df: pd.DataFrame) -> np.ndarray:
        """Return uncalibrated raw log-odds (`decision_function`) for each row."""
        X_trans = self.transform_features(features_df)
        return np.asarray(
            self.pipeline.named_steps["classifier"].decision_function(X_trans),
            dtype=float,
        )

    def predict_calibrated_proba(self, features_df: pd.DataFrame) -> np.ndarray:
        """Return sigmoid-calibrated probabilities of Home Credit TARGET=1 in [0, 1]."""
        raw_scores = self.predict_raw_scores(features_df)
        return self.calibrator.predict_proba(raw_scores)
