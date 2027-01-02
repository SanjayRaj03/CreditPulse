"""Explainability utilities (SHAP aggregation to canonical features and additivity checks)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.features.builder import MODEL_FEATURE_COLUMNS


def map_encoded_feature_to_canonical(encoded_name: str) -> str:
    """Map a ColumnTransformer output feature name back to one of the 14 canonical features.

    Examples:
        'amounts__income_total' -> 'income_total'
        'other_numeric__employment_days' -> 'employment_days'
        'binary__owns_car' -> 'owns_car'
        'categorical__income_type_Working' -> 'income_type'
        'categorical__occupation_type_High skill tech staff' -> 'occupation_type'
    """
    # Strip the ColumnTransformer step prefix (e.g. 'amounts__', 'categorical__')
    raw_name = encoded_name.split("__", 1)[1] if "__" in encoded_name else encoded_name

    # Exact match for numeric / binary features
    if raw_name in MODEL_FEATURE_COLUMNS:
        return raw_name

    # Prefix match for one-hot encoded categoricals (e.g. 'income_type_Working')
    # Sort longest-first to avoid prefix collisions if feature names share prefixes.
    for canonical in sorted(MODEL_FEATURE_COLUMNS, key=len, reverse=True):
        if raw_name.startswith(f"{canonical}_"):
            return canonical

    raise ValueError(f"Could not map encoded feature '{encoded_name}' to any canonical feature.")


def aggregate_shap_to_original_features(
    shap_values_2d: np.ndarray,
    encoded_feature_names: list[str] | np.ndarray,
) -> pd.DataFrame:
    """Sum encoded-column SHAP values back into the 14 canonical original features.

    Preserves exact additivity: for every row,
    `sum(grouped_shap_values) == sum(encoded_shap_values)`.
    """
    shap_arr = np.asarray(shap_values_2d, dtype=float)
    if shap_arr.ndim != 2:
        raise ValueError(f"Expected 2D SHAP array (n_samples, n_features), got shape {shap_arr.shape}.")

    names = [str(n) for n in encoded_feature_names]
    if shap_arr.shape[1] != len(names):
        raise ValueError(
            f"SHAP column count ({shap_arr.shape[1]}) does not match feature names ({len(names)})."
        )

    grouped = pd.DataFrame(0.0, index=range(shap_arr.shape[0]), columns=list(MODEL_FEATURE_COLUMNS))
    for col_idx, enc_name in enumerate(names):
        canonical = map_encoded_feature_to_canonical(enc_name)
        grouped[canonical] += shap_arr[:, col_idx]

    return grouped
