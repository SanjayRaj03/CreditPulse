"""Phase 4, Batch 3 (Part 1): Calibration CV comparison and threshold table on validation.

Follows docs/ml/ML_ARCHITECTURE.md sections 6 and 7:
- Trains the approved HistGradientBoostingClassifier pipeline ONCE on the training split.
- Scores the validation split to obtain raw log-odds (`decision_function`) and uncalibrated
  probabilities (`predict_proba`).
- Compares Uncalibrated, Sigmoid (Platt scaling), and Isotonic calibration using 5-fold
  stratified cross-validation WITHIN the validation set (Brier score, log loss, ECE,
  and 10-bin calibration curve).
- Produces a validation threshold table using out-of-fold calibrated probabilities.
- Strictly does NOT touch the test split and does NOT save a release model artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from sklearn.base import BaseEstimator
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from ml.data.loader import DEFAULT_RAW_DATA_PATH, TARGET_COLUMN, load_and_split_cash_loans
from ml.features.builder import build_features_from_dataset
from ml.preprocessing.pipeline import build_preprocessor

RANDOM_STATE = 42
CALIBRATION_CV_SPLITS = 5

THRESHOLD_GRID: tuple[float, ...] = (
    0.04,
    0.05,
    0.06,
    0.08,
    0.10,
    0.12,
    0.15,
    0.18,
    0.20,
    0.25,
    0.30,
)


class SigmoidScoreCalibrator(BaseEstimator):
    """Platt scaling: fits a 1D logistic curve mapping raw model scores to probabilities."""

    def fit(self, raw_scores: np.ndarray, y: np.ndarray) -> SigmoidScoreCalibrator:
        scores_2d = np.asarray(raw_scores, dtype=float).reshape(-1, 1)
        y_arr = np.asarray(y, dtype=int)
        # Virtually unregularized 2-parameter Platt scaling (slope + intercept).
        self.model_ = LogisticRegression(alpha=1e-9, max_iter=1000)
        self.model_.fit(scores_2d, y_arr)
        return self

    def predict_proba(self, raw_scores: np.ndarray) -> np.ndarray:
        check_is_fitted(self, "model_")
        scores_2d = np.asarray(raw_scores, dtype=float).reshape(-1, 1)
        return self.model_.predict_proba(scores_2d)[:, 1]


class IsotonicScoreCalibrator(BaseEstimator):
    """Non-parametric monotonic calibration mapping raw scores to [0, 1] probabilities."""

    def fit(self, raw_scores: np.ndarray, y: np.ndarray) -> IsotonicScoreCalibrator:
        scores_1d = np.asarray(raw_scores, dtype=float).ravel()
        y_arr = np.asarray(y, dtype=float)
        self.model_ = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        self.model_.fit(scores_1d, y_arr)
        return self

    def predict_proba(self, raw_scores: np.ndarray) -> np.ndarray:
        check_is_fitted(self, "model_")
        scores_1d = np.asarray(raw_scores, dtype=float).ravel()
        return np.clip(np.asarray(self.model_.predict(scores_1d), dtype=float), 0.0, 1.0)


@dataclass(frozen=True)
class CalibrationBin:
    bin_index: int
    count: int
    prob_min: float
    prob_max: float
    mean_predicted: float
    observed_rate: float
    abs_gap: float


@dataclass(frozen=True)
class CalibrationResult:
    method: str
    brier_score: float
    log_loss: float
    ece_10bin: float
    roc_auc: float
    pr_auc: float
    mean_prob: float
    min_prob: float
    max_prob: float
    bins: tuple[CalibrationBin, ...]


@dataclass(frozen=True)
class ThresholdRow:
    threshold: float
    flagged_count: int
    flagged_pct: float
    precision: float
    recall: float
    f1: float
    tn: int
    fp: int
    fn: int
    tp: int


def build_approved_hgb_pipeline() -> Pipeline:
    """Build the approved HistGradientBoostingClassifier pipeline (unfitted)."""
    return Pipeline(
        steps=[
            ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=False)),
            (
                "classifier",
                HistGradientBoostingClassifier(
                    learning_rate=0.05,
                    max_iter=300,
                    max_leaf_nodes=15,
                    min_samples_leaf=150,
                    random_state=RANDOM_STATE,
                    early_stopping=False,
                ),
            ),
        ]
    )


def compute_calibration_bins(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    n_bins: int = 10,
) -> tuple[tuple[CalibrationBin, ...], float]:
    """Compute equal-frequency (quantile) calibration bins and Expected Calibration Error (ECE).

    Quantile bins keep every decile well populated (~4,173 validation rows each) so
    observed positive rates are stable even at an 8.35% base rate.
    """
    y_arr = np.asarray(y_true, dtype=float)
    p_arr = np.asarray(y_prob, dtype=float)
    n = len(y_arr)

    order = np.argsort(p_arr, kind="mergesort")
    y_sorted = y_arr[order]
    p_sorted = p_arr[order]

    indices = np.array_split(np.arange(n), n_bins)
    bins: list[CalibrationBin] = []
    ece = 0.0
    for idx_num, idx in enumerate(indices, start=1):
        if len(idx) == 0:
            continue
        p_bin = p_sorted[idx]
        y_bin = y_sorted[idx]
        mean_p = float(np.mean(p_bin))
        obs_r = float(np.mean(y_bin))
        gap = abs(mean_p - obs_r)
        ece += (len(idx) / n) * gap
        bins.append(
            CalibrationBin(
                bin_index=idx_num,
                count=int(len(idx)),
                prob_min=float(np.min(p_bin)),
                prob_max=float(np.max(p_bin)),
                mean_predicted=mean_p,
                observed_rate=obs_r,
                abs_gap=gap,
            )
        )
    return tuple(bins), float(ece)


def evaluate_calibration_method(
    method: str,
    y_true: np.ndarray,
    y_prob: np.ndarray,
) -> CalibrationResult:
    """Compute Brier score, log loss, ECE, ranking metrics, and 10-bin calibration curve."""
    p_clipped = np.clip(np.asarray(y_prob, dtype=float), 1e-12, 1.0 - 1e-12)
    bins, ece = compute_calibration_bins(y_true, y_prob, n_bins=10)
    return CalibrationResult(
        method=method,
        brier_score=float(brier_score_loss(y_true, y_prob)),
        log_loss=float(log_loss(y_true, p_clipped)),
        ece_10bin=ece,
        roc_auc=float(roc_auc_score(y_true, y_prob)),
        pr_auc=float(average_precision_score(y_true, y_prob)),
        mean_prob=float(np.mean(y_prob)),
        min_prob=float(np.min(y_prob)),
        max_prob=float(np.max(y_prob)),
        bins=bins,
    )


def cross_validate_calibrators(
    raw_scores: np.ndarray,
    uncalibrated_probs: np.ndarray,
    y_val: np.ndarray,
    n_splits: int = CALIBRATION_CV_SPLITS,
    random_state: int = RANDOM_STATE,
) -> tuple[dict[str, CalibrationResult], dict[str, np.ndarray]]:
    """Compare uncalibrated, sigmoid, and isotonic calibration via stratified CV on validation."""
    n = len(y_val)
    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)

    oof_sigmoid = np.zeros(n, dtype=float)
    oof_isotonic = np.zeros(n, dtype=float)

    for fit_idx, eval_idx in cv.split(raw_scores.reshape(-1, 1), y_val):
        sig = SigmoidScoreCalibrator().fit(raw_scores[fit_idx], y_val[fit_idx])
        oof_sigmoid[eval_idx] = sig.predict_proba(raw_scores[eval_idx])

        iso = IsotonicScoreCalibrator().fit(raw_scores[fit_idx], y_val[fit_idx])
        oof_isotonic[eval_idx] = iso.predict_proba(raw_scores[eval_idx])

    oof_map = {
        "uncalibrated": np.asarray(uncalibrated_probs, dtype=float),
        "sigmoid": oof_sigmoid,
        "isotonic": oof_isotonic,
    }
    results = {
        name: evaluate_calibration_method(name, y_val, probs)
        for name, probs in oof_map.items()
    }
    return results, oof_map


def compute_threshold_table(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    thresholds: Sequence[float] = THRESHOLD_GRID,
) -> tuple[ThresholdRow, ...]:
    """Compute flagged share, precision, recall, F1, and confusion counts across thresholds."""
    n = len(y_true)
    rows: list[ThresholdRow] = []
    for thr in thresholds:
        y_pred = (y_prob >= thr).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
        flagged = int(y_pred.sum())
        rows.append(
            ThresholdRow(
                threshold=float(thr),
                flagged_count=flagged,
                flagged_pct=100.0 * flagged / n,
                precision=float(precision_score(y_true, y_pred, zero_division=0)),
                recall=float(recall_score(y_true, y_pred, zero_division=0)),
                f1=float(f1_score(y_true, y_pred, zero_division=0)),
                tn=int(tn),
                fp=int(fp),
                fn=int(fn),
                tp=int(tp),
            )
        )
    return tuple(rows)


def compute_band_breakdown(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold_medium: float,
    threshold_high: float,
) -> list[dict[str, float | int | str]]:
    """Summarize borrower share and observed TARGET=1 rate in Low / Medium / High bands."""
    if not (0.0 < threshold_medium < threshold_high < 1.0):
        raise ValueError("Thresholds must satisfy 0 < threshold_medium < threshold_high < 1.")

    n = len(y_true)
    bands = [
        ("Low", y_prob < threshold_medium),
        ("Medium", (y_prob >= threshold_medium) & (y_prob < threshold_high)),
        ("High", y_prob >= threshold_high),
    ]
    out: list[dict[str, float | int | str]] = []
    for label, mask in bands:
        cnt = int(mask.sum())
        pos = int(y_true[mask].sum())
        out.append(
            {
                "band": label,
                "count": cnt,
                "share_pct": 100.0 * cnt / n,
                "positives": pos,
                "observed_rate_pct": (100.0 * pos / cnt) if cnt > 0 else 0.0,
                "share_of_all_positives_pct": 100.0 * pos / int(y_true.sum()),
            }
        )
    return out


def run_validation_calibration_and_thresholds(
    raw_path: Path | str = DEFAULT_RAW_DATA_PATH,
) -> tuple[dict[str, CalibrationResult], str, tuple[ThresholdRow, ...], np.ndarray, np.ndarray]:
    """Fit approved HGB on train, compare calibrators via 5-fold CV on validation, build threshold table."""
    split = load_and_split_cash_loans(raw_path, random_state=RANDOM_STATE)

    # Strictly train and validation only; split.test is NEVER accessed.
    X_train = build_features_from_dataset(split.train)
    y_train = split.train[TARGET_COLUMN].to_numpy(dtype=int)

    X_val = build_features_from_dataset(split.validation)
    y_val = split.validation[TARGET_COLUMN].to_numpy(dtype=int)

    pipe = build_approved_hgb_pipeline()
    pipe.fit(X_train, y_train)

    clf = pipe.named_steps["classifier"]
    X_val_trans = pipe.named_steps["preprocessor"].transform(X_val)
    raw_scores = clf.decision_function(X_val_trans)
    uncal_probs = clf.predict_proba(X_val_trans)[:, 1]

    cal_results, oof_map = cross_validate_calibrators(raw_scores, uncal_probs, y_val)

    # Choose between sigmoid and isotonic by lower out-of-fold Brier score (tie-break: log loss)
    best_cal = min(
        ("sigmoid", "isotonic"),
        key=lambda m: (cal_results[m].brier_score, cal_results[m].log_loss),
    )

    threshold_rows = compute_threshold_table(y_val, oof_map[best_cal])
    return cal_results, best_cal, threshold_rows, y_val, oof_map[best_cal]


def main() -> None:
    cal_results, best_cal, threshold_rows, y_val, best_probs = run_validation_calibration_and_thresholds()

    print("=== 5-FOLD CV CALIBRATION COMPARISON ON VALIDATION (n=41,735) ===")
    print(
        f"{'Method':14s} | {'Brier':>9s} | {'LogLoss':>9s} | {'ECE(10)':>9s} | "
        f"{'ROC-AUC':>8s} | {'PR-AUC':>8s} | {'MeanP':>7s} | {'Range':>17s}"
    )
    print("-" * 100)
    for name in ("uncalibrated", "sigmoid", "isotonic"):
        r = cal_results[name]
        print(
            f"{r.method:14s} | {r.brier_score:9.6f} | {r.log_loss:9.6f} | {r.ece_10bin:9.6f} | "
            f"{r.roc_auc:8.4f} | {r.pr_auc:8.4f} | {r.mean_prob:7.4f} | [{r.min_prob:.4f}, {r.max_prob:.4f}]"
        )

    print(f"\nWinner between sigmoid & isotonic (by CV Brier / LogLoss): {best_cal}")

    for name in ("uncalibrated", "sigmoid", "isotonic"):
        print(f"\n-- 10-Bin Quantile Calibration Curve: {name} --")
        print(f"{'Bin':>3s} | {'Count':>5s} | {'Prob range':>17s} | {'MeanPred':>8s} | {'ObsRate':>8s} | {'|Gap|':>8s}")
        for b in cal_results[name].bins:
            print(
                f"{b.bin_index:3d} | {b.count:5d} | [{b.prob_min:.4f}, {b.prob_max:.4f}] | "
                f"{b.mean_predicted:8.4f} | {b.observed_rate:8.4f} | {b.abs_gap:8.4f}"
            )

    print(f"\n=== VALIDATION THRESHOLD TABLE ({best_cal}, out-of-fold calibrated probs) ===")
    print(
        f"{'Thr':>6s} | {'Flagged':>7s} | {'Flag%':>6s} | {'Prec':>6s} | {'Rec':>6s} | "
        f"{'F1':>6s} | {'TN':>6s} | {'FP':>6s} | {'FN':>6s} | {'TP':>5s}"
    )
    print("-" * 85)
    for row in threshold_rows:
        print(
            f"{row.threshold:6.2f} | {row.flagged_count:7d} | {row.flagged_pct:5.2f}% | "
            f"{row.precision:6.4f} | {row.recall:6.4f} | {row.f1:6.4f} | "
            f"{row.tn:6d} | {row.fp:6d} | {row.fn:6d} | {row.tp:5d}"
        )

    print("\n=== CANDIDATE RISK BAND BREAKDOWNS (for threshold proposal) ===")
    for med, hi in ((0.08, 0.15), (0.08, 0.18), (0.10, 0.18), (0.10, 0.20)):
        print(f"\nBands: Low < {med:.2f} | Medium [{med:.2f}, {hi:.2f}) | High >= {hi:.2f}")
        for b in compute_band_breakdown(y_val, best_probs, med, hi):
            print(
                f"  {str(b['band']):6s}: n={b['count']:5d} ({b['share_pct']:5.2f}%) | "
                f"TARGET=1: {b['positives']:4d} (obs rate={b['observed_rate_pct']:5.2f}%, "
                f"captures {b['share_of_all_positives_pct']:5.2f}% of all positives)"
            )


if __name__ == "__main__":
    main()
