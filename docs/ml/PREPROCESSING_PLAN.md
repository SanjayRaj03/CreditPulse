# CreditPulse – Preprocessing Plan (Phase 3, Batch 2)

**Status:** Phase 3 / Batch 2 – Draft for review.
**Scope:** Exact boundary between the stateless **shared feature module** (`ml/features/builder.py`, built now) and the stateful **Phase 4 preprocessing pipeline** (fitted on the training split only in Phase 4). No fitting or training has been done.

---

## 1. Two-Stage Design (Why This Split Matters)

CreditPulse separates feature construction into two strict layers so there is **zero training/serving skew** and **zero data leakage**:

```mermaid
flowchart LR
    RAW["Raw Home Credit row (training)"] --> MAP["map_dataset_to_app_format()"]
    APP["Live financial_profiles row (API)"] --> FM
    MAP --> FM["Stage 1: Shared Feature Module (ml/features/builder.py) — STATELESS"]
    FM --> PIPE["Stage 2: Phase 4 Preprocessing Pipeline (scikit-learn) — FITTED ON TRAIN ONLY"]
    PIPE --> MOD["Model + Calibrator + SHAP"]
```

- **Stage 1 (`ml/features/builder.py`)** is completely **stateless**: it computes deterministic values from a single borrower's inputs without looking at any other row. Both offline training and the live API call this exact code.
- **Stage 2 (Phase 4 pipeline)** is **stateful**: every median, 99.5th percentile cap, rare-category list, one-hot encoder, and scaler is fitted on the **training split only** (194,762 rows), saved inside the versioned Joblib artifact, and applied unchanged to validation, test, and live predictions.

---

## 2. Stage 1 – Done in the Shared Feature Module (`ml/features/builder.py`)

| Step | Input | Output / Rule |
|---|---|---|
| Dataset-to-app mapping | Raw Home Credit columns | Renames to canonical DB/API names; maps `Y`/`N` flags to `bool`; converts `DAYS_EMPLOYED == 365243` to `no_employment_date = True` and `employment_start_date = None`; rejects any other positive `DAYS_EMPLOYED` |
| Input validation | App-format record(s) | Enforces `income_total > 0`, `loan_amount > 0`, `loan_annuity > 0` (required for live API; nullable only for offline training data), finite numbers, employment XOR rule (date OR `no_employment_date`, never both/neither), non-future `employment_start_date` vs UTC `assessment_date` |
| Employment features | `employment_start_date`, `no_employment_date`, `assessment_date` | `employment_days = (assessment_date - employment_start_date).days` (`>= 0`, `NaN` if `no_employment_date = True`); `employment_days_missing = 1` if `no_employment_date` else `0` |
| Raw ratios (calculated **before** any capping) | `income_total`, `loan_amount`, `loan_annuity` | `loan_to_income_ratio = loan_amount / income_total`; `payment_to_income_ratio = loan_annuity / income_total`; `implied_loan_term = loan_amount / loan_annuity` |
| Missing values preserved | `occupation_type`, `loan_annuity`, `employment_days` | Kept as `None`/`NaN` (no imputation here) |
| Canonical column order | All 14 approved features | Returns exact `MODEL_FEATURE_COLUMNS` order |

---

## 3. Stage 2 – Fitted on Training Data Only in Phase 4 (`scikit-learn` Pipeline)

All rules below were **approved** in Phase 3 Batch 1 (`DATA_QUALITY_REPORT.md`, `ML_ARCHITECTURE.md`) and will be implemented inside a `scikit-learn` `ColumnTransformer` / `Pipeline` in Phase 4:

| Step | Columns affected | Fitted parameter (train only) | Behaviour on validation / test / live |
|---|---|---|---|
| **1. Missing annuity imputation** | `loan_annuity` (and derived `payment_to_income_ratio`, `implied_loan_term` where annuity was missing) | Training medians of `loan_annuity`, `payment_to_income_ratio`, `implied_loan_term` | Fills any missing value using the saved training medians (live API already requires `loan_annuity`) |
| **2. Outlier capping (winsorization)** | `income_total`, `loan_amount`, `loan_annuity`, `loan_to_income_ratio`, `payment_to_income_ratio` | Upper cap = **99.5th percentile** of each column on the training split | Clips values above the saved upper cap; **no rows are ever dropped**. Applied **after** raw ratios were calculated in Stage 1 |
| **3. Missing occupation** | `occupation_type` | None (constant fill `"Not stated"`) | Replaces `None`/`NaN` with `"Not stated"` |
| **4. Rare-category grouping** | `income_type`, `education_type` | `income_type` categories with **< 100 training rows** (`Maternity leave`, `Unemployed`, `Student`) learned from train → `"Other"`; `education_type` maps `"Academic degree"` → `"Higher education"` | Database keeps original values; unseen live categories map safely to `"Other"`. All 18 occupations and 6 housing types stay separate |
| **5. Missing `employment_days`** | `employment_days` | Training median (for Logistic Regression, and tested vs native missing handling for tree models) | Indicator `employment_days_missing` always preserves the missingness signal |
| **6. Model-specific transforms** | Numeric & boolean & categorical features | **Logistic Regression:** `log1p` on skewed amounts (`income_total`, `loan_amount`, `loan_annuity`), `StandardScaler` on numeric features, `OneHotEncoder(handle_unknown="ignore")` on categoricals.<br>**Tree models (Decision Tree, Random Forest, Gradient Boosting / XGBoost):** capped values **without** `log1p` or scaling; `OneHotEncoder(handle_unknown="ignore")` on categoricals | Identical fitted encoders and scalers applied at inference |

---

## 4. Order of Operations & SHAP Traceability

1. **Raw values → Stage 1 ratios → Stage 2 capping → Stage 2 `log1p` (LR only) & scaling (LR only) → One-hot encoding → Model.**
2. **Why ratios come before capping:** if `income_total` and `loan_amount` were capped independently first, a high-income borrower taking a proportionally large loan would get a distorted ratio. Computing ratios from raw values first preserves the true affordability relationship, and capping the ratios afterwards bounds extreme ratio outliers.
3. **SHAP aggregation back to 14 canonical features:** because `OneHotEncoder` expands categorical columns into multiple binary columns, Phase 4 SHAP computation will sum the encoded column SHAP values back into each of the **14 canonical feature names** from `MODEL_FEATURE_COLUMNS` before saving to `prediction_explanations`.
4. **Leakage & parity verification in Phase 4:**
   - Pipeline fitted strictly via `pipeline.fit(X_train, y_train)`.
   - Automated leakage check confirming validation/test rows never alter learned caps, medians, or category lists.
   - Automated parity check confirming raw dataset rows and equivalent `AppProfileInput` objects produce identical transformed feature vectors and identical predictions.
