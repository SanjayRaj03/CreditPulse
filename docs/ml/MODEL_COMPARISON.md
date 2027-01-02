# CreditPulse – Model Comparison & Tuning Report (Phase 4, Batch 2)

**Status:** Approved (`HistGradientBoostingClassifier` selected; updated 2027-01-02).
**Reproduced by:** `python -m ml.training.compare_models`
**Scope rules enforced:**
- Hyperparameters tuned via **3-fold stratified cross-validation inside the training split only** (`n = 194,762`, `random_state = 42`), with the entire preprocessing pipeline fitted independently inside each fold (zero leakage).
- All final comparison metrics measured on the **validation split only** (`n = 41,735`; 3,483 positives = `8.346%`).
- **Test split untouched.** No probability calibration, no risk thresholds chosen, and no release artifact saved.

---

## 1. Validation Comparison Table

| Model | Best hyperparameters (3-fold CV on train) | CV ROC-AUC | CV PR-AUC | **Val ROC-AUC** | **Val PR-AUC** | **Val Brier** | CV time | Refit time |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Dummy (`strategy="prior"`, Batch 1 ref) | – | – | – | 0.5000 | 0.0835 | 0.07649 | – | – |
| Logistic Regression (baseline) | default (`alpha=1.0`, no resampling) | 0.6399 | 0.1382 | 0.6431 | 0.1398 | 0.07487 | 4.1s | 1.20s |
| Decision Tree (tuned) | `max_depth=10, min_samples_leaf=200` | 0.6544 | 0.1514 | 0.6696 | 0.1587 | 0.07405 | 37.5s | 2.34s |
| Random Forest (tuned) | `n_estimators=200, max_depth=12, min_samples_leaf=50` | 0.6594 | 0.1517 | 0.6666 | 0.1545 | 0.07434 | 62.2s | 7.83s |
| **HistGradientBoosting (scikit-learn, tuned)** | `lr=0.05, max_iter=300, max_leaf_nodes=15, min_samples_leaf=150` | **0.6894** | **0.1726** | 0.6967 | **0.1809** | **0.07307** | 174.4s | **4.71s** |
| **XGBoost (tuned)** | `lr=0.03, max_depth=5, min_child_weight=20, n_estimators=400, subsample=0.8, colsample_bytree=0.8` | 0.6882 | 0.1725 | **0.6980** | 0.1807 | **0.07307** | 295.4s | 9.36s |

*Preprocessing note:* Logistic Regression uses `for_linear=True` (`log1p` on the 3 monetary amounts + `StandardScaler` + median-imputed `employment_days`). Decision Tree and Random Forest use `for_linear=False, impute_employment_days=True`. HistGradientBoosting and XGBoost use `for_linear=False, impute_employment_days=False` (native missingness for `employment_days`, alongside `employment_days_missing`).

---

## 2. SHAP Sample Check (200 Validation Rows)

Both top gradient-boosting models were verified with `shap.TreeExplainer` and our canonical 14-feature aggregator (`ml/explainability/shap_utils.py`):

| Check | **HistGradientBoosting (tuned)** | **XGBoost (tuned)** |
|---|---|---|
| Confirmed SHAP output unit (`shap_unit`) | `log-odds (raw decision_function)` | `log-odds (raw margin)` |
| Base value (log-odds) | `-2.5719` | `-2.4006` |
| Max additivity error (`\|base + sum(shap) - raw_output\|`) | **`5.33e-15`** | `3.45e-06` |
| Max error summing encoded SHAP back to 14 canonical features | **`4.44e-16`** | `0.0` |
| Batch time (200 rows) | `0.144s` | `0.133s` |
| Single-borrower SHAP time only (excludes preprocessing, DB, network) | **`0.44 ms`** | `11.90 ms` |

**Top features by mean |SHAP| on the 200-row sample (log-odds scale, model contribution — not causation):**
- **HistGradientBoosting:** `implied_loan_term` (`0.330`), `employment_days` (`0.240`), `education_type` (`0.118`), `owns_car` (`0.079`), `occupation_type` (`0.071`), `loan_annuity` (`0.068`), `loan_amount` (`0.061`), `income_type` (`0.050`).
- **XGBoost:** `implied_loan_term` (`0.340`), `employment_days` (`0.233`), `education_type` (`0.119`), `occupation_type` (`0.088`), `owns_car` (`0.084`), `income_type` (`0.070`), `loan_annuity` (`0.068`), `loan_amount` (`0.052`).

Both models rank similar top features on this 200-row sample, though this small sample check does not by itself prove stability across the full dataset or over time.

**Limitation noted (`implied_loan_term` dominance):** `implied_loan_term` (`loan_amount / loan_annuity`) has the largest mean |SHAP| by a clear margin (`~0.33`). Because payment period units are undocumented and the ratio reflects loan pricing/structure alongside tenure, heavy reliance on this single derived ratio is a notable model limitation (documented further in `CALIBRATION_AND_THRESHOLDS.md` and the upcoming model card).

---

## 3. Model Recommendation

### Recommended MVP Model: **`HistGradientBoostingClassifier` (scikit-learn)**
Configuration: `learning_rate=0.05, max_iter=300, max_leaf_nodes=15, min_samples_leaf=150, random_state=42` with `build_preprocessor(for_linear=False, impute_employment_days=False)`.

### Why the Gain Over Logistic Regression Justifies the Complexity
- **Substantial ranking & precision lift:** Compared with Logistic Regression (`0.6431` Val ROC-AUC, `0.1398` Val PR-AUC, `0.07487` Brier), `HistGradientBoostingClassifier` delivers **+0.0536 ROC-AUC** (`0.6967`), **+0.0411 PR-AUC** (`0.1809` — a **+29.4% relative gain**, rising from 1.67× to **2.17×** the `8.35%` base rate), and **−0.00180 Brier score** (`0.07307`).
- **Plausible data explanation:** Phase 3 profiling showed non-linear (inverted-U) `TARGET` rates for `implied_loan_term` and `loan_amount`, and `implied_loan_term` is the largest SHAP driver on the 200-row sample. A linear Logistic Regression cannot capture non-linear or interaction patterns without additional feature engineering, which likely explains part of the improvement.
- **Acceptable operational cost:** Refitting on all 194,762 training rows takes **4.71 seconds**, and single-borrower `TreeExplainer` SHAP computation alone takes **0.44 ms** (excluding preprocessing, database I/O, and network latency, which must still be measured end-to-end in Phase 5/7).

### Why `HistGradientBoostingClassifier` Over `XGBoost`
Per our approved policy in `TECHNOLOGY_STACK.md` and `ML_ARCHITECTURE.md`: **"XGBoost is kept only if it clearly beats simpler models."**
- **Very small difference in metrics:** `HistGradientBoostingClassifier` leads slightly on 3-fold training CV ROC-AUC (`0.6894` vs `0.6882`) and validation PR-AUC (`0.1809` vs `0.1807`), matches on validation Brier (`0.07307` vs `0.07307`), and trails validation ROC-AUC by only `0.0013` (`0.6967` vs `0.6980`). That 0.0013 difference does **not** meet our bar for adding an extra library.
- **Simpler runtime stack:** `HistGradientBoostingClassifier` is built into `scikit-learn`. **`xgboost` will be kept out of the runtime requirements planned for deployment** (used only for offline Phase 4.2 comparison), keeping the Phase 5/8 backend container smaller (~55 MB saved), reducing Joblib serialization dependency risk, training **2× faster** (`4.71s` vs `9.36s`), and running single-row SHAP computation faster (`0.44 ms` vs `11.9 ms`, SHAP step only) at float64 precision (`5.33e-15` additivity error).
- **Decision (approved):** `HistGradientBoostingClassifier` is selected for the MVP; `xgboost` is excluded from deployment runtime dependencies.

### Remaining Limitations Noted
- Absolute discrimination (`~0.70` ROC-AUC) reflects the approved MVP feature scope (no external bureau scores `EXT_SOURCE_1–3`, no age/gender/family fields, no repayment-history tables).
- Calibration, threshold selection, one-time test evaluation, artifact packaging, and the model card happen next in **Phase 4, Batch 3**.
