"""Phase 4, Batch 1 baseline training and validation evaluation.

Trains:
1. DummyClassifier baseline (`strategy="prior"`, predicts training base rate).
2. Logistic Regression baseline (default regularization, no resampling, no class weights,
   no tuning, no calibration) using the approved preprocessing pipeline fitted on
   training data only.

Evaluates strictly on the VALIDATION split only. Never accesses or evaluates the test split,
and does NOT save a release model artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline

from ml.data.loader import DEFAULT_RAW_DATA_PATH, TARGET_COLUMN, load_and_split_cash_loans
from ml.features.builder import build_features_from_dataset
from ml.preprocessing.pipeline import build_preprocessor

DEFAULT_THRESHOLDS: tuple[float, ...] = (0.05, 0.0835, 0.10, 0.15, 0.20, 0.30, 0.50)


@dataclass(frozen=True)
class ThresholdMetrics:
    threshold: float
    flagged_count: int
    flagged_rate: float
    precision: float
    recall: float
    f1: float
    accuracy: float
    tn: int
    fp: int
    fn: int
    tp: int


@dataclass(frozen=True)
class ModelEvaluation:
    name: str
    roc_auc: float
    pr_auc: float
    brier_score: float
    mean_predicted_prob: float
    min_predicted_prob: float
    max_predicted_prob: float
    threshold_metrics: tuple[ThresholdMetrics, ...]


def evaluate_probabilities(
    name: str,
    y_true: np.ndarray,
    y_prob: np.ndarray,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> ModelEvaluation:
    """Compute ranking, calibration, and threshold-level metrics on validation labels."""
    roc_auc = float(roc_auc_score(y_true, y_prob))
    pr_auc = float(average_precision_score(y_true, y_prob))
    brier = float(brier_score_loss(y_true, y_prob))

    rows: list[ThresholdMetrics] = []
    n = len(y_true)
    for thr in thresholds:
        y_pred = (y_prob >= thr).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
        flagged = int(y_pred.sum())
        rows.append(
            ThresholdMetrics(
                threshold=float(thr),
                flagged_count=flagged,
                flagged_rate=flagged / n,
                precision=float(precision_score(y_true, y_pred, zero_division=0)),
                recall=float(recall_score(y_true, y_pred, zero_division=0)),
                f1=float(f1_score(y_true, y_pred, zero_division=0)),
                accuracy=float(accuracy_score(y_true, y_pred)),
                tn=int(tn),
                fp=int(fp),
                fn=int(fn),
                tp=int(tp),
            )
        )

    return ModelEvaluation(
        name=name,
        roc_auc=roc_auc,
        pr_auc=pr_auc,
        brier_score=brier,
        mean_predicted_prob=float(np.mean(y_prob)),
        min_predicted_prob=float(np.min(y_prob)),
        max_predicted_prob=float(np.max(y_prob)),
        threshold_metrics=tuple(rows),
    )


def build_logistic_baseline_pipeline() -> Pipeline:
    """Construct the unfitted Logistic Regression baseline pipeline (no resampling/tuning)."""
    return Pipeline(
        steps=[
            ("preprocessor", build_preprocessor(for_linear=True)),
            ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )


def run_baseline_validation(
    raw_path: Path | str = DEFAULT_RAW_DATA_PATH,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> tuple[ModelEvaluation, ModelEvaluation, Pipeline, dict[str, object]]:
    """Train dummy and Logistic Regression baselines on train and evaluate on validation ONLY."""
    split = load_and_split_cash_loans(raw_path, random_state=42)

    # Strictly train and validation only; split.test is intentionally untouched.
    X_train = build_features_from_dataset(split.train)
    y_train = split.train[TARGET_COLUMN].to_numpy(dtype=int)

    X_val = build_features_from_dataset(split.validation)
    y_val = split.validation[TARGET_COLUMN].to_numpy(dtype=int)

    # 1. Dummy baseline (predicts training class prior)
    dummy = DummyClassifier(strategy="prior")
    dummy.fit(X_train, y_train)
    dummy_probs = dummy.predict_proba(X_val)[:, 1]
    dummy_eval = evaluate_probabilities("Dummy (prior)", y_val, dummy_probs, thresholds=thresholds)

    # 2. Logistic Regression baseline (no resampling, no tuning, no calibration)
    lr_pipeline = build_logistic_baseline_pipeline()
    lr_pipeline.fit(X_train, y_train)
    lr_probs = lr_pipeline.predict_proba(X_val)[:, 1]
    lr_eval = evaluate_probabilities(
        "Logistic Regression (baseline)", y_val, lr_probs, thresholds=thresholds
    )

    preprocessor = lr_pipeline.named_steps["preprocessor"]
    capper = preprocessor.named_steps["cap_outliers"]
    grouper = preprocessor.named_steps["group_categories"]
    col_tf = preprocessor.named_steps["column_transform"]

    metadata: dict[str, object] = {
        "n_train": len(X_train),
        "train_positives": int(y_train.sum()),
        "train_base_rate": float(y_train.mean()),
        "n_val": len(X_val),
        "val_positives": int(y_val.sum()),
        "val_base_rate": float(y_val.mean()),
        "n_transformed_features": len(col_tf.get_feature_names_out()),
        "upper_caps_99_5": capper.upper_bounds_,
        "frequent_income_types": sorted(grouper.frequent_income_types_),
        "rare_income_types_grouped": sorted(grouper.rare_income_types_seen_),
        "lr_n_iter": int(lr_pipeline.named_steps["classifier"].n_iter_[0]),
    }

    return dummy_eval, lr_eval, lr_pipeline, metadata


def _print_evaluation(ev: ModelEvaluation) -> None:
    print(f"\n=== {ev.name} (Validation Set) ===")
    print(
        f"ROC-AUC: {ev.roc_auc:.4f} | PR-AUC: {ev.pr_auc:.4f} | Brier: {ev.brier_score:.5f} | "
        f"Prob range: [{ev.min_predicted_prob:.4f}, {ev.max_predicted_prob:.4f}] (mean={ev.mean_predicted_prob:.4f})"
    )
    print(
        f"{'Thr':>7s} | {'Flagged':>8s} | {'Flag%':>6s} | {'Prec':>6s} | {'Rec':>6s} | "
        f"{'F1':>6s} | {'Acc':>6s} | {'TN':>6s} | {'FP':>6s} | {'FN':>6s} | {'TP':>6s}"
    )
    print("-" * 97)
    for row in ev.threshold_metrics:
        print(
            f"{row.threshold:7.4f} | {row.flagged_count:8d} | {100 * row.flagged_rate:5.2f}% | "
            f"{row.precision:6.4f} | {row.recall:6.4f} | {row.f1:6.4f} | {row.accuracy:6.4f} | "
            f"{row.tn:6d} | {row.fp:6d} | {row.fn:6d} | {row.tp:6d}"
        )


def main() -> None:
    dummy_eval, lr_eval, _, meta = run_baseline_validation()
    print("=== TRAINING FITTED ARTIFACT SUMMARY (TRAIN SPLIT ONLY) ===")
    print(f"Train rows: {meta['n_train']} (positives: {meta['train_positives']}, rate: {100 * meta['train_base_rate']:.3f}%)")
    print(f"Val rows  : {meta['n_val']} (positives: {meta['val_positives']}, rate: {100 * meta['val_base_rate']:.3f}%)")
    print(f"Transformed feature count: {meta['n_transformed_features']} | LR iterations: {meta['lr_n_iter']}")
    print("99.5th percentile caps (train only):")
    for col, val in meta["upper_caps_99_5"].items():  # type: ignore[union-attr]
        print(f"  {col:25s}: {val:.4f}")
    print(f"Frequent income types kept: {meta['frequent_income_types']}")
    print(f"Rare income types -> Other: {meta['rare_income_types_grouped']}")

    _print_evaluation(dummy_eval)
    _print_evaluation(lr_eval)


if __name__ == "__main__":
    main()
