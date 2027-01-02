"""Phase 4, Batch 3 (Part 2): Final model training, one-time test evaluation, and artifact release.

Strictly follows docs/ml/ML_ARCHITECTURE.md:
1. Fits the approved HistGradientBoostingClassifier pipeline on the training split (194,762 rows).
2. Fits the approved SigmoidScoreCalibrator on the full validation split (41,735 rows).
3. Evaluates the untouched test split (41,735 rows) ONCE — no tuning or threshold changes after.
4. Saves the versioned Joblib bundle, `metadata.json`, and `.sha256` file in `ml/artifacts/v1.0.0/`.
5. Verifies reload parity and SHAP additivity on the saved artifact.
"""

from __future__ import annotations

import json
import platform
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap
import sklearn

from ml.data.loader import DEFAULT_RAW_DATA_PATH, TARGET_COLUMN, load_and_split_cash_loans
from ml.evaluation.calibration import (
    RANDOM_STATE,
    SigmoidScoreCalibrator,
    build_approved_hgb_pipeline,
    compute_band_breakdown,
    compute_threshold_table,
    evaluate_calibration_method,
)
from ml.features.builder import MODEL_FEATURE_COLUMNS, build_features_from_dataset
from ml.inference.bundle import CreditRiskModelBundle
from ml.inference.predictor import CreditRiskPredictor, compute_file_sha256

VERSION_LABEL = "v1.0.0"
DEFAULT_ARTIFACTS_ROOT = Path("ml/artifacts")
APPROVED_THRESHOLD_MEDIUM = 0.08
APPROVED_THRESHOLD_HIGH = 0.15

OFFICIAL_TARGET_DEFINITION = (
    "Target variable (1 - client with payment difficulties: he/she had late payment "
    "more than X days on at least one of the first Y installments of the loan in our "
    "sample, 0 - all other cases)"
)
TRAINING_POPULATION_DESCRIPTION = (
    "Home Credit Default Risk (application_train.csv) filtered to Cash loans only "
    "(NAME_CONTRACT_TYPE == 'Cash loans'; 278,232 of 307,511 rows)."
)


def _calibration_result_to_dict(res: Any) -> dict[str, Any]:
    return {
        "method": res.method,
        "roc_auc": round(res.roc_auc, 6),
        "pr_auc": round(res.pr_auc, 6),
        "brier_score": round(res.brier_score, 6),
        "log_loss": round(res.log_loss, 6),
        "ece_10bin": round(res.ece_10bin, 6),
        "mean_prob": round(res.mean_prob, 6),
        "min_prob": round(res.min_prob, 6),
        "max_prob": round(res.max_prob, 6),
        "calibration_bins": [asdict(b) for b in res.bins],
    }


def train_evaluate_and_release(
    raw_path: Path | str = DEFAULT_RAW_DATA_PATH,
    artifacts_root: Path | str = DEFAULT_ARTIFACTS_ROOT,
    version_label: str = VERSION_LABEL,
) -> tuple[Path, dict[str, Any]]:
    """Run final train/val fit, one-time test evaluation, and save versioned artifacts."""
    split = load_and_split_cash_loans(raw_path, random_state=RANDOM_STATE)

    X_train = build_features_from_dataset(split.train)
    y_train = split.train[TARGET_COLUMN].to_numpy(dtype=int)

    X_val = build_features_from_dataset(split.validation)
    y_val = split.validation[TARGET_COLUMN].to_numpy(dtype=int)

    X_test = build_features_from_dataset(split.test)
    y_test = split.test[TARGET_COLUMN].to_numpy(dtype=int)

    # 1. Fit approved HGB pipeline on TRAIN only
    pipeline = build_approved_hgb_pipeline()
    pipeline.fit(X_train, y_train)

    # 2. Fit approved Sigmoid calibrator on full VALIDATION set
    val_trans = pipeline.named_steps["preprocessor"].transform(X_val)
    val_raw_scores = np.asarray(
        pipeline.named_steps["classifier"].decision_function(val_trans), dtype=float
    )
    calibrator = SigmoidScoreCalibrator().fit(val_raw_scores, y_val)

    bundle = CreditRiskModelBundle(
        version_label=version_label,
        pipeline=pipeline,
        calibrator=calibrator,
        feature_columns=MODEL_FEATURE_COLUMNS,
        shap_unit="log-odds (raw decision_function)",
    )

    # Validation metrics (in-sample calibrator fit; OOF CV validation metrics are in CALIBRATION_AND_THRESHOLDS.md)
    val_cal_probs = bundle.predict_calibrated_proba(X_val)
    val_eval = evaluate_calibration_method("sigmoid_full_val", y_val, val_cal_probs)

    # 3. ONE-TIME evaluation on the untouched TEST split
    test_uncal_probs = pipeline.predict_proba(X_test)[:, 1]
    test_cal_probs = bundle.predict_calibrated_proba(X_test)

    test_uncal_eval = evaluate_calibration_method("uncalibrated_test", y_test, test_uncal_probs)
    test_cal_eval = evaluate_calibration_method("sigmoid_test", y_test, test_cal_probs)
    test_bands = compute_band_breakdown(
        y_test,
        test_cal_probs,
        threshold_medium=APPROVED_THRESHOLD_MEDIUM,
        threshold_high=APPROVED_THRESHOLD_HIGH,
    )
    test_thresholds = compute_threshold_table(
        y_test,
        test_cal_probs,
        thresholds=(APPROVED_THRESHOLD_MEDIUM, APPROVED_THRESHOLD_HIGH),
    )

    # 4. Save versioned artifact folder
    version_dir = Path(artifacts_root) / version_label
    version_dir.mkdir(parents=True, exist_ok=True)

    artifact_filename = "model_bundle.joblib"
    bundle_path = version_dir / artifact_filename
    joblib.dump(bundle, bundle_path, compress=3)

    sha256_hex = compute_file_sha256(bundle_path)
    (version_dir / f"{artifact_filename}.sha256").write_text(
        f"{sha256_hex}  {artifact_filename}\n",
        encoding="utf-8",
    )

    clf = pipeline.named_steps["classifier"]
    metadata: dict[str, Any] = {
        "version_label": version_label,
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifact_filename": artifact_filename,
        "artifact_sha256": sha256_hex,
        "artifact_size_bytes": bundle_path.stat().st_size,
        "model_type": "HistGradientBoostingClassifier",
        "hyperparameters": {
            "learning_rate": clf.learning_rate,
            "max_iter": clf.max_iter,
            "max_leaf_nodes": clf.max_leaf_nodes,
            "min_samples_leaf": clf.min_samples_leaf,
            "random_state": clf.random_state,
            "early_stopping": clf.early_stopping,
        },
        "calibration_method": "sigmoid",
        "calibration_params": {
            "slope": float(calibrator.model_.coef_[0][0]),
            "intercept": float(calibrator.model_.intercept_[0]),
        },
        "shap_unit": bundle.shap_unit,
        "feature_list": list(MODEL_FEATURE_COLUMNS),
        "target_column": TARGET_COLUMN,
        "target_definition": OFFICIAL_TARGET_DEFINITION,
        "training_population": TRAINING_POPULATION_DESCRIPTION,
        "random_seed": RANDOM_STATE,
        "split_sizes": {
            "train": {"rows": len(X_train), "positives": int(y_train.sum()), "rate": round(float(y_train.mean()), 6)},
            "validation": {"rows": len(X_val), "positives": int(y_val.sum()), "rate": round(float(y_val.mean()), 6)},
            "test": {"rows": len(X_test), "positives": int(y_test.sum()), "rate": round(float(y_test.mean()), 6)},
        },
        "recommended_thresholds": {
            "threshold_medium": APPROVED_THRESHOLD_MEDIUM,
            "threshold_high": APPROVED_THRESHOLD_HIGH,
        },
        "runtime_library_versions": {
            "python": platform.python_version(),
            "scikit-learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "joblib": joblib.__version__,
            "shap": shap.__version__,
        },
        "validation_metrics_final_calibrator": _calibration_result_to_dict(val_eval),
        "test_metrics_uncalibrated": _calibration_result_to_dict(test_uncal_eval),
        "test_metrics_calibrated": _calibration_result_to_dict(test_cal_eval),
        "test_risk_bands": test_bands,
        "test_threshold_metrics": [asdict(r) for r in test_thresholds],
    }

    meta_path = version_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    # 5. Immediate post-save verification: reload via SHA-256 check, verify identical preds & SHAP
    predictor = CreditRiskPredictor.from_artifact_dir(version_dir, expected_sha256=sha256_hex)
    reloaded_probs = predictor.bundle.predict_calibrated_proba(X_test.iloc[:50])
    np.testing.assert_allclose(reloaded_probs, test_cal_probs[:50], rtol=0.0, atol=0.0)

    sample_exp = predictor.predict_single_with_explanation(X_test.iloc[[0]])
    shap_sum = sum(c.shap_value for c in sample_exp.contributions)
    additivity_err = abs((sample_exp.shap_base_value + shap_sum) - sample_exp.raw_score)
    if additivity_err > 1e-10:
        raise RuntimeError(f"SHAP additivity check failed on reloaded artifact: err={additivity_err}")

    return version_dir, metadata


def main() -> None:
    version_dir, meta = train_evaluate_and_release()

    print(f"=== RELEASE ARTIFACT SAVED: {version_dir} ===")
    print(f"Version : {meta['version_label']}")
    print(f"SHA-256 : {meta['artifact_sha256']}")
    print(f"Size    : {meta['artifact_size_bytes']:,} bytes")
    print(f"Sigmoid : slope={meta['calibration_params']['slope']:.6f}, intercept={meta['calibration_params']['intercept']:.6f}")
    print(f"Runtime : {meta['runtime_library_versions']}")

    print("\n=== ONE-TIME TEST SET EVALUATION (n=41,735; 3,483 positives = 8.346%) ===")
    for label, key in (
        ("Uncalibrated HGB (test)", "test_metrics_uncalibrated"),
        ("Sigmoid-calibrated HGB (test)", "test_metrics_calibrated"),
    ):
        m = meta[key]
        print(
            f"  {label:30s}: ROC-AUC={m['roc_auc']:.4f} | PR-AUC={m['pr_auc']:.4f} | "
            f"Brier={m['brier_score']:.6f} | LogLoss={m['log_loss']:.6f} | "
            f"ECE(10)={m['ece_10bin']:.6f} | Range=[{m['min_prob']:.4f}, {m['max_prob']:.4f}] | Mean={m['mean_prob']:.4f}"
        )

    print("\n-- 10-Bin Quantile Calibration Curve (Calibrated Test Set) --")
    print(f"{'Bin':>3s} | {'Count':>5s} | {'Prob range':>17s} | {'MeanPred':>8s} | {'ObsRate':>8s} | {'|Gap|':>8s}")
    for b in meta["test_metrics_calibrated"]["calibration_bins"]:
        print(
            f"{b['bin_index']:3d} | {b['count']:5d} | [{b['prob_min']:.4f}, {b['prob_max']:.4f}] | "
            f"{b['mean_predicted']:8.4f} | {b['observed_rate']:8.4f} | {b['abs_gap']:8.4f}"
        )

    print("\n-- Risk Band Breakdown (Test Set; Low < 0.08 | Medium [0.08, 0.15) | High >= 0.15) --")
    for b in meta["test_risk_bands"]:
        print(
            f"  {b['band']:6s}: n={b['count']:5d} ({b['share_pct']:5.2f}%) | "
            f"TARGET=1: {b['positives']:4d} (obs rate={b['observed_rate_pct']:5.2f}%, "
            f"captures {b['share_of_all_positives_pct']:5.2f}% of all positives)"
        )

    print("\n-- Binary Threshold Metrics (Test Set) --")
    for r in meta["test_threshold_metrics"]:
        print(
            f"  Thr={r['threshold']:.2f}: flagged={r['flagged_count']:5d} ({r['flagged_pct']:5.2f}%) | "
            f"Prec={r['precision']:.4f} | Rec={r['recall']:.4f} | F1={r['f1']:.4f} | "
            f"TN={r['tn']} FP={r['fp']} FN={r['fn']} TP={r['tp']}"
        )


if __name__ == "__main__":
    main()
