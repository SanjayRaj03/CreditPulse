"""Phase 4, Batch 2 model comparison and training-only cross-validation tuning.

Compares on the VALIDATION split (never touches the test split):
1. Logistic Regression (Batch 1 baseline + small CV check on C)
2. Decision Tree (tuned via 3-fold stratified CV inside train)
3. Random Forest (tuned via 3-fold stratified CV inside train)
4. scikit-learn HistGradientBoostingClassifier (tuned via 3-fold stratified CV inside train)
5. XGBoost (XGBClassifier, hist method, tuned via 3-fold stratified CV inside train)

Also checks that SHAP TreeExplainer runs cleanly on a small validation sample for the
best tree model, verifies the additivity check in that model's raw output unit, and
verifies aggregation back to the 14 canonical features.

Does NOT touch the test split, calibrate, choose risk thresholds, or save a release model.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import shap
from scipy.special import logit
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from ml.data.loader import DEFAULT_RAW_DATA_PATH, TARGET_COLUMN, load_and_split_cash_loans
from ml.explainability.shap_utils import aggregate_shap_to_original_features
from ml.features.builder import build_features_from_dataset
from ml.preprocessing.pipeline import build_preprocessor

CV_SPLITS = 3
RANDOM_STATE = 42


@dataclass(frozen=True)
class CandidateResult:
    name: str
    best_params: dict[str, Any]
    cv_roc_auc: float
    cv_pr_auc: float
    val_roc_auc: float
    val_pr_auc: float
    val_brier: float
    cv_time_sec: float
    refit_time_sec: float
    mean_pred_prob: float
    max_pred_prob: float


def build_candidate_specs() -> list[tuple[str, Pipeline, dict[str, list[Any]]]]:
    """Define the small, laptop-friendly candidate grids (fitted inside full pipelines)."""
    return [
        (
            "Logistic Regression (baseline, default alpha=1.0)",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor(for_linear=True)),
                    ("classifier", LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)),
                ]
            ),
            {"classifier__alpha": [1.0]},
        ),
        (
            "Decision Tree (tuned)",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=True)),
                    ("classifier", DecisionTreeClassifier(random_state=RANDOM_STATE)),
                ]
            ),
            {
                "classifier__max_depth": [4, 6, 8, 10],
                "classifier__min_samples_leaf": [50, 200],
            },
        ),
        (
            "Random Forest (tuned)",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=True)),
                    (
                        "classifier",
                        RandomForestClassifier(
                            n_estimators=200,
                            random_state=RANDOM_STATE,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            {
                "classifier__max_depth": [8, 12],
                "classifier__min_samples_leaf": [50, 150],
            },
        ),
        (
            "HistGradientBoosting (scikit-learn, tuned)",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=False)),
                    (
                        "classifier",
                        HistGradientBoostingClassifier(
                            random_state=RANDOM_STATE,
                            early_stopping=False,
                        ),
                    ),
                ]
            ),
            {
                "classifier__max_iter": [150, 300],
                "classifier__learning_rate": [0.05, 0.1],
                "classifier__max_leaf_nodes": [15, 31],
                "classifier__min_samples_leaf": [50, 150],
            },
        ),
        (
            "XGBoost (tuned)",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor(for_linear=False, impute_employment_days=False)),
                    (
                        "classifier",
                        XGBClassifier(
                            tree_method="hist",
                            eval_metric="logloss",
                            subsample=0.8,
                            colsample_bytree=0.8,
                            random_state=RANDOM_STATE,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            {
                "classifier__n_estimators": [200, 400],
                "classifier__learning_rate": [0.03, 0.07],
                "classifier__max_depth": [3, 5],
                "classifier__min_child_weight": [20, 100],
            },
        ),
    ]


def verify_shap_on_sample(
    model_name: str,
    fitted_pipeline: Pipeline,
    X_sample: pd.DataFrame,
) -> dict[str, Any]:
    """Run SHAP TreeExplainer on a small sample and check raw-output additivity."""
    preprocessor = fitted_pipeline.named_steps["preprocessor"]
    clf = fitted_pipeline.named_steps["classifier"]

    X_trans = preprocessor.transform(X_sample)
    feature_names = preprocessor.named_steps["column_transform"].get_feature_names_out()

    t0 = time.perf_counter()
    explainer = shap.TreeExplainer(clf)
    raw_shap = explainer.shap_values(X_trans)
    elapsed_batch = time.perf_counter() - t0

    # Single-row timing check (for NFR-PERF-1 reference)
    t_single0 = time.perf_counter()
    _ = explainer.shap_values(X_trans[:1])
    single_row_ms = (time.perf_counter() - t_single0) * 1000.0

    # Handle 3D output (n_samples, n_features, 2) for sklearn RF/DT vs 2D for GB/XGB
    if isinstance(raw_shap, list):
        shap_2d = np.asarray(raw_shap[1], dtype=float)
        base_val = float(np.asarray(explainer.expected_value).ravel()[1])
    elif np.asarray(raw_shap).ndim == 3:
        shap_2d = np.asarray(raw_shap)[:, :, 1].astype(float)
        base_val = float(np.asarray(explainer.expected_value).ravel()[1])
    else:
        shap_2d = np.asarray(raw_shap, dtype=float)
        base_val = float(np.asarray(explainer.expected_value).ravel()[0])

    # Determine raw model output in the model's expected SHAP unit
    if isinstance(clf, XGBClassifier):
        expected_unit = "log-odds (raw margin)"
        raw_model_output = clf.predict(X_trans, output_margin=True)
    elif isinstance(clf, HistGradientBoostingClassifier):
        expected_unit = "log-odds (raw decision_function)"
        raw_model_output = clf.decision_function(X_trans)
    else:
        expected_unit = "uncalibrated probability units"
        raw_model_output = clf.predict_proba(X_trans)[:, 1]

    reconstructed = base_val + shap_2d.sum(axis=1)
    max_abs_err = float(np.max(np.abs(reconstructed - raw_model_output)))

    # Also verify exact preservation when summing back to the 14 canonical features
    grouped_df = aggregate_shap_to_original_features(shap_2d, feature_names)
    max_group_diff = float(np.max(np.abs(grouped_df.sum(axis=1).to_numpy() - shap_2d.sum(axis=1))))

    top_mean_abs = grouped_df.abs().mean().sort_values(ascending=False).head(8).to_dict()

    # Check whether predicted prob == sigmoid(raw_model_output) for log-odds models
    prob_check_err = None
    if isinstance(clf, (XGBClassifier, HistGradientBoostingClassifier)):
        probs = clf.predict_proba(X_trans)[:, 1]
        prob_check_err = float(np.max(np.abs(logit(np.clip(probs, 1e-12, 1 - 1e-12)) - raw_model_output)))

    return {
        "model_name": model_name,
        "sample_size": len(X_sample),
        "expected_unit": expected_unit,
        "base_value": base_val,
        "max_additivity_error": max_abs_err,
        "max_grouping_error": max_group_diff,
        "prob_logit_check_error": prob_check_err,
        "batch_time_sec": elapsed_batch,
        "single_row_ms": single_row_ms,
        "top_mean_abs_shap": top_mean_abs,
    }


def run_model_comparison(
    raw_path: Path | str = DEFAULT_RAW_DATA_PATH,
) -> tuple[list[CandidateResult], dict[str, Any]]:
    """Run training-only CV tuning and validation evaluation for all candidates."""
    split = load_and_split_cash_loans(raw_path, random_state=RANDOM_STATE)

    # Strictly train and validation only; split.test is NEVER accessed.
    X_train = build_features_from_dataset(split.train)
    y_train = split.train[TARGET_COLUMN].to_numpy(dtype=int)

    X_val = build_features_from_dataset(split.validation)
    y_val = split.validation[TARGET_COLUMN].to_numpy(dtype=int)

    cv = StratifiedKFold(n_splits=CV_SPLITS, shuffle=True, random_state=RANDOM_STATE)
    scoring = {"roc_auc": "roc_auc", "pr_auc": "average_precision"}

    results: list[CandidateResult] = []
    fitted_tree_models: dict[str, tuple[float, Pipeline]] = {}

    for name, pipeline, param_grid in build_candidate_specs():
        print(f"\n>>> Running {CV_SPLITS}-fold CV on TRAIN for: {name} ...", flush=True)
        t0 = time.perf_counter()
        grid = GridSearchCV(
            estimator=pipeline,
            param_grid=param_grid,
            scoring=scoring,
            refit="roc_auc",
            cv=cv,
            n_jobs=1,  # parallelism handled inside RF/XGB; keeps memory predictable on laptop
            return_train_score=False,
        )
        grid.fit(X_train, y_train)
        cv_elapsed = time.perf_counter() - t0

        best_idx = int(grid.best_index_)
        cv_roc = float(grid.cv_results_["mean_test_roc_auc"][best_idx])
        cv_pr = float(grid.cv_results_["mean_test_pr_auc"][best_idx])
        refit_sec = float(grid.refit_time_)

        best_pipe: Pipeline = grid.best_estimator_
        val_probs = best_pipe.predict_proba(X_val)[:, 1]

        res = CandidateResult(
            name=name,
            best_params={k.replace("classifier__", ""): v for k, v in grid.best_params_.items()},
            cv_roc_auc=cv_roc,
            cv_pr_auc=cv_pr,
            val_roc_auc=float(roc_auc_score(y_val, val_probs)),
            val_pr_auc=float(average_precision_score(y_val, val_probs)),
            val_brier=float(brier_score_loss(y_val, val_probs)),
            cv_time_sec=cv_elapsed,
            refit_time_sec=refit_sec,
            mean_pred_prob=float(np.mean(val_probs)),
            max_pred_prob=float(np.max(val_probs)),
        )
        results.append(res)
        print(
            f"    Done in {cv_elapsed:.1f}s (refit {refit_sec:.2f}s) | "
            f"CV ROC-AUC={res.cv_roc_auc:.4f}, PR-AUC={res.cv_pr_auc:.4f} | "
            f"VAL ROC-AUC={res.val_roc_auc:.4f}, PR-AUC={res.val_pr_auc:.4f}, Brier={res.val_brier:.5f} | "
            f"best={res.best_params}",
            flush=True,
        )

        if not name.startswith("Logistic Regression"):
            fitted_tree_models[name] = (res.val_roc_auc, best_pipe)

    # Pick the best tree model by validation ROC-AUC and verify SHAP on a 200-row sample
    best_tree_name, (_, best_tree_pipe) = max(fitted_tree_models.items(), key=lambda kv: kv[1][0])
    print(f"\n>>> Checking SHAP TreeExplainer on 200 validation rows for best tree model: {best_tree_name} ...", flush=True)
    shap_report = verify_shap_on_sample(best_tree_name, best_tree_pipe, X_val.iloc[:200])

    return results, shap_report


def main() -> None:
    results, shap_report = run_model_comparison()

    print("\n================ VALIDATION COMPARISON SUMMARY ================")
    print(
        f"{'Model':42s} | {'CV ROC':>7s} | {'Val ROC':>7s} | {'Val PR':>7s} | "
        f"{'Brier':>8s} | {'CV(s)':>6s} | {'Fit(s)':>6s}"
    )
    print("-" * 102)
    for r in results:
        print(
            f"{r.name:42s} | {r.cv_roc_auc:7.4f} | {r.val_roc_auc:7.4f} | {r.val_pr_auc:7.4f} | "
            f"{r.val_brier:8.5f} | {r.cv_time_sec:6.1f} | {r.refit_time_sec:6.2f}"
        )

    print("\n================ SHAP CHECK (BEST TREE MODEL, 200 ROWS) ================")
    for k, v in shap_report.items():
        if k == "top_mean_abs_shap":
            print("  top_mean_abs_shap:")
            for feat, val in v.items():
                print(f"    {feat:26s}: {val:.5f}")
        else:
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
