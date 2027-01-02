# CreditPulse – Baseline Evaluation Report (Phase 4, Batch 1)

**Status:** Phase 4 / Batch 1 – Real validation results (no test split used; no tuning; no calibration; no release model saved).
**Reproduced by:** `python -m ml.training.baseline`
**Environment:** Python 3.13.5 (`.venv`) — verified imports for `pandas 3.1.2`, `numpy 2.6.0`, `scikit-learn 1.10.0`, `joblib 1.6.0`, `xgboost 3.5.0`, `shap 0.55.0`.

---

## 1. Experimental Setup

- **Population:** Home Credit `application_train.csv`, filtered to cash loans only (278,232 rows).
- **Target:** Official Home Credit `TARGET` ("payment difficulties"; X days and Y installments undocumented).
- **Split:** Stratified 70/15/15 (`random_state=42`):
  - **Training:** 194,762 rows (16,255 positives, **8.346%**) — used to fit preprocessing and models.
  - **Validation:** 41,735 rows (3,483 positives, **8.346%**) — used for all metrics below.
  - **Test:** 41,735 rows — **untouched**.
- **Resampling / class weights:** None (preserves native probability scale).
- **Preprocessing fitted on training split only (`ml/preprocessing/pipeline.py`):**
  - 99.5th percentile upper caps (applied after Stage 1 raw ratios):
    - `income_total`: `563,377.50`
    - `loan_amount`: `2,044,932.14`
    - `loan_annuity`: `81,109.69`
    - `loan_to_income_ratio`: `15.0000`
    - `payment_to_income_ratio`: `0.5607`
  - `income_type` kept (`>= 100` train rows): `Commercial associate`, `Pensioner`, `State servant`, `Working`. Grouped into `"Other"`: `Maternity leave`, `Student`, `Unemployed`.
  - `education_type`: `Academic degree` merged into `Higher education`.
  - Missing `occupation_type` filled with `"Not stated"`; missing numeric values imputed with training medians; `log1p` on the 3 monetary amounts + `StandardScaler` on continuous numerics; `OneHotEncoder(handle_unknown="ignore")`.
  - Output feature dimension after encoding: **44** columns.
  - Logistic Regression (`max_iter=1000`, `random_state=42`) converged in **36 iterations**.

---

## 2. Validation Summary (Dummy vs Logistic Regression Baseline)

| Model | ROC-AUC | PR-AUC | Brier score | Predicted prob range | Mean predicted prob |
|---|---:|---:|---:|---|---:|
| **Dummy (`strategy="prior"`)** | 0.5000 | 0.0835 | 0.07649 | `[0.0835, 0.0835]` | 0.0835 |
| **Logistic Regression (baseline)** | **0.6431** | **0.1398** | **0.07487** | `[0.0042, 0.3229]` | 0.0835 |

---

## 3. Threshold & Confusion Matrix Analysis (Validation Set, n = 41,735)

### A. Dummy Baseline (`strategy="prior"`)

| Threshold | Flagged | Flagged % | Precision | Recall | F1 | Accuracy | TN | FP | FN | TP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0500 | 41,735 | 100.00% | 0.0835 | 1.0000 | 0.1541 | 0.0835 | 0 | 38,252 | 0 | 3,483 |
| 0.0835 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |
| 0.1000 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |
| 0.1500 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |
| 0.2000 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |
| 0.3000 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |
| 0.5000 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |

### B. Logistic Regression Baseline (No Resampling, Uncalibrated)

| Threshold | Flagged | Flagged % | Precision | Recall | F1 | Accuracy | TN | FP | FN | TP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0500 | 33,468 | 80.19% | 0.0930 | 0.8932 | 0.1684 | 0.2637 | 7,895 | 30,357 | 372 | 3,111 |
| 0.0835 | 18,111 | 43.40% | 0.1214 | 0.6314 | 0.2037 | 0.5880 | 22,340 | 15,912 | 1,284 | 2,199 |
| 0.1000 | 12,863 | 30.82% | 0.1341 | 0.4953 | 0.2111 | 0.6910 | 27,114 | 11,138 | 1,758 | 1,725 |
| 0.1500 | 2,476 | 5.93% | 0.1878 | 0.1335 | 0.1561 | 0.8795 | 36,241 | 2,011 | 3,018 | 465 |
| 0.2000 | 236 | 0.57% | 0.2246 | 0.0152 | 0.0285 | 0.9134 | 38,069 | 183 | 3,430 | 53 |
| 0.3000 | 1 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,251 | 1 | 3,483 | 0 |
| 0.5000 | 0 | 0.00% | 0.0000 | 0.0000 | 0.0000 | 0.9165 | 38,252 | 0 | 3,483 | 0 |

---

## 4. Honest Interpretation of Baseline Results

1. **Clear lift over random, but modest absolute discrimination:** Logistic Regression improves ROC-AUC from `0.5000` to `0.6431` and raises PR-AUC by **1.67×** over the `0.0835` base rate (`0.1398`). At threshold `0.15`, the flagged top 5.93% has a `18.78%` observed positive rate (**2.25×** the base rate).
2. **Why discrimination is modest (expected):**
   - By approved design, we excluded external bureau scores (`EXT_SOURCE_1–3`), age (`DAYS_BIRTH`), gender, family fields, and all separate repayment-history tables (`bureau`, `previous_application`, `installments_payments`).
   - Logistic Regression is strictly linear in the transformed features, whereas Phase 3 profiling showed non-linear inverted-U relationships for `loan_amount` and `implied_loan_term`. Tree-based models in Phase 4, Batch 2 will test whether non-linear interactions improve ranking.
3. **Why default threshold `0.50` and accuracy fail:** With an 8.35% base rate and no resampling, the highest predicted probability on validation is `0.3229`, so threshold `0.50` flags **0 borrowers** (0% recall) while still reporting `91.65%` accuracy—identical to the dummy model.
4. **Probability scale preserved:** Because no resampling or class weighting was used, the mean predicted probability (`0.0835`) matches the validation base rate (`0.0835`), and Brier score improves from `0.07649` (dummy) to `0.07487`. Formal calibration comparison happens in Phase 4, Batch 2.
