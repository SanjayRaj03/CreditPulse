# CreditPulse – Model Card (`v1.0.0`)

**Status:** Phase 4 / Batch 3 (Part 2) – Final MVP release evaluation (evaluated once on the untouched test split; nothing was tuned or changed after test evaluation).

> **NOT FOR REAL LENDING DECISIONS:** This model is a **decision-support and educational/portfolio demonstration prototype** trained on a historical public competition dataset. It must **never** be used to make real-world loan approvals, rejections, pricing decisions, or credit denials, and makes **no claim of regulatory compliance** or fairness across demographic groups.

---

## 1. Model Identity & Artifacts

| Field | Value |
|---|---|
| Version label | `v1.0.0` |
| Model family | `HistGradientBoostingClassifier` (`scikit-learn 1.10.0`) |
| Hyperparameters | `learning_rate=0.05`, `max_iter=300`, `max_leaf_nodes=15`, `min_samples_leaf=150`, `early_stopping=False`, `random_state=42` |
| Calibration | Post-hoc **Sigmoid (Platt scaling)** fitted on full validation set (`slope=1.108373`, `intercept=0.239060`) |
| SHAP explanation | `shap.TreeExplainer` explaining raw `decision_function` (**unit: `log-odds (raw decision_function)`**), summed back to the 14 canonical features (not calibrated probability units) |
| Recommended starting thresholds | `threshold_medium = 0.08`, `threshold_high = 0.15` (Admin-configurable; never approve/reject cut-offs) |
| Artifact path (gitignored) | `ml/artifacts/v1.0.0/model_bundle.joblib` (`227,376` bytes) |
| Artifact SHA-256 | `d232e0185b76862ac33a8bb692f89ceeb856c2b0d7ae5dea960d8c44da197a32` |
| Runtime dependencies | Python `3.13.5`, `scikit-learn 1.10.0`, `pandas 3.1.2`, `numpy 2.6.0`, `joblib 1.6.0`, `shap 0.55.0` (**`xgboost` excluded from runtime deployment**) |

---

## 2. Intended Use & Out-of-Scope Uses

- **Intended use:** Powers the CreditPulse MVP web application to estimate a calibrated probability of Home Credit `TARGET = 1`, assign a configurable Low / Medium / High review category, and display per-borrower relative SHAP contributions for fictional or demonstration cash-loan records.
- **Out-of-scope uses:**
  - Real consumer lending, underwriting, automated loan approval/rejection, or adverse-action notices.
  - Revolving loans / credit cards, SME lending, or corporate credit.
  - Real personal customer data (prohibited in MVP until retention and erasure controls exist).
  - Causal claims ("feature X caused default").

---

## 3. Data, Target Definition & Features

- **Source:** Home Credit Default Risk (`application_train.csv`, Kaggle: https://www.kaggle.com/competitions/home-credit-default-risk/data). *Competition licence terms must be checked before redistribution.*
- **Population:** Filtered to **Cash loans only** (`NAME_CONTRACT_TYPE == "Cash loans"`, `278,232` of `307,511` rows; `29,279` revolving loans excluded).
- **Exact Target Definition (verbatim from `HomeCredit_columns_description.csv`):**
  > `TARGET`: *"Target variable (1 - client with payment difficulties: he/she had late payment more than X days on at least one of the first Y installments of the loan in our sample, 0 - all other cases)"*
  - `X`, `Y`, observation dates, and prediction horizon are **undocumented**. Do **not** label this "12-month default".
- **Stratified Split (`random_state=42`, 0 duplicate `SK_ID_CURR`):**
  - Train: `194,762` rows (`16,255` positives, `8.346%`) — preprocessing + HGB model fitted here only.
  - Validation: `41,735` rows (`3,483` positives, `8.346%`) — model selection, calibration CV, final sigmoid calibrator fit, and threshold proposal.
  - Test: `41,735` rows (`3,483` positives, `8.346%`) — evaluated **once** below.
- **14 Canonical Features:**
  - **9 entered:** `income_total`, `loan_amount`, `loan_annuity`, `income_type`, `education_type`, `housing_type`, `owns_realty`, `owns_car`, `occupation_type` (nullable).
  - **5 calculated (`ml/features/builder.py`):** `employment_days`, `employment_days_missing`, `loan_to_income_ratio`, `payment_to_income_ratio`, `implied_loan_term`.
  - **Excluded:** `EXT_SOURCE_1–3`, `CODE_GENDER`, `DAYS_BIRTH` (age), `NAME_FAMILY_STATUS`, `CNT_FAM_MEMBERS`, `CNT_CHILDREN`, bureau/repayment tables.
  - **Preprocessing (train only):** raw ratios first, then 99.5th percentile upper caps on amounts and ratios; `income_type` `< 100` train rows → `"Other"`; `Academic degree` → `"Higher education"`; missing `occupation_type` → `"Not stated"`; missing `loan_annuity` → training median; native missingness for `employment_days`.

---

## 4. Final One-Time Test Set Evaluation (`n = 41,735`; Base Rate = `8.346%`)

### A. Overall Metrics (Test vs Validation Reference)

| Split / Variant | ROC-AUC | PR-AUC | Brier score | Log loss | ECE (10 quantile bins) | Prob range | Mean prob |
|---|---:|---:|---:|---:|---:|---|---:|
| Validation (OOF 5-fold sigmoid CV) | 0.6966 | 0.1808 | 0.073041 | 0.267602 | 0.002601 | `[0.0037, 0.5248]` | 0.0835 |
| **Test – Uncalibrated HGB** | 0.6946 | 0.1755 | 0.073295 | 0.268476 | 0.005316 | `[0.0045, 0.4162]` | 0.0833 |
| **Test – Sigmoid-calibrated HGB (`v1.0.0`)** | **0.6946** | **0.1755** | **0.073292** | **0.268380** | **0.004092** | `[0.0032, 0.4661]` | **0.0832** |

### B. 10-Bin Quantile Calibration Curve (Calibrated Test Set)

| Decile | Count | Prob range | Mean predicted | Observed rate | \|Gap\| |
|---:|---:|---|---:|---:|---:|
| 1 | 4,174 | `[0.0032, 0.0296]` | 0.0217 | 0.0223 | 0.0005 |
| 2 | 4,174 | `[0.0296, 0.0398]` | 0.0350 | 0.0319 | 0.0032 |
| 3 | 4,174 | `[0.0398, 0.0479]` | 0.0439 | 0.0441 | 0.0002 |
| 4 | 4,174 | `[0.0479, 0.0561]` | 0.0519 | 0.0472 | 0.0047 |
| 5 | 4,174 | `[0.0561, 0.0651]` | 0.0604 | 0.0594 | 0.0010 |
| 6 | 4,173 | `[0.0651, 0.0764]` | 0.0704 | 0.0812 | 0.0108 |
| 7 | 4,173 | `[0.0764, 0.0926]` | 0.0840 | 0.0858 | 0.0018 |
| 8 | 4,173 | `[0.0926, 0.1186]` | 0.1045 | 0.1107 | 0.0062 |
| 9 | 4,173 | `[0.1187, 0.1647]` | 0.1396 | 0.1416 | 0.0021 |
| 10 | 4,173 | `[0.1647, 0.4661]` | 0.2208 | 0.2104 | 0.0104 |

### C. Risk Band Breakdown on Test Set (`Low < 0.08`, `Medium [0.08, 0.15)`, `High >= 0.15`)

| Risk band | Test borrowers | Share of test set | Observed `TARGET=1` | Observed rate | Lift vs 8.35% base | Share of all positives |
|---|---:|---:|---:|---:|---:|---:|
| **Low** (`< 0.08`) | 26,117 | 62.58% | 1,271 | **4.87%** | 0.58× | 36.49% |
| **Medium** (`[0.08, 0.15)`) | 10,364 | 24.83% | 1,169 | **11.28%** | 1.35× | 33.56% |
| **High** (`>= 0.15`) | 5,254 | 12.59% | 1,043 | **19.85%** | **2.38×** | 29.95% |

- At `>= 0.08` (Medium + High): flags `37.42%` (`15,618`), precision `0.1416`, recall `0.6351`, F1 `0.2316` (`TN=24,846`, `FP=13,406`, `FN=1,271`, `TP=2,212`).
- At `>= 0.15` (High only): flags `12.59%` (`5,254`), precision `0.1985`, recall `0.2995`, F1 `0.2388` (`TN=34,041`, `FP=4,211`, `FN=2,440`, `TP=1,043`).

---

## 5. Known Limitations, Bias & Ethics

1. **Not for real lending decisions:** Trained solely on a historical public dataset with undocumented geography, currency, and time period; never validated on a real lender's applicants.
2. **Modest absolute discrimination (`0.6946` test ROC-AUC):** Nearly 36.5% of payment-difficulty cases still fall in the Low band, and ~80% of High-band borrowers did not experience `TARGET = 1`. Predictions must support—never replace—human review.
3. **`implied_loan_term` dominance:** The single derived ratio `loan_amount / loan_annuity` is the largest SHAP driver (`~0.33` log-odds on the validation sample). Its payment period unit is undocumented, and it blends tenure with lender interest/fee pricing; changing pricing structure can shift predictions significantly.
4. **No credit/repayment history:** Bureau records and prior installment histories are absent from the MVP feature set.
5. **Incomplete target definition & no temporal validation:** `X` days, `Y` installments, and prediction horizon are undocumented; `application_train.csv` has no application dates, so temporal drift could not be evaluated.
6. **Possible selection bias:** Credit datasets typically contain labels only for approved applicants (*unverified from raw files; confirm in official documentation*).
7. **Sensitive attributes & proxy bias (no fairness claims):** Direct protected attributes (`CODE_GENDER`, `DAYS_BIRTH`, `NAME_FAMILY_STATUS`, `CNT_FAM_MEMBERS`, `CNT_CHILDREN`) were excluded, **but** kept features (`education_type`, `occupation_type`, `housing_type`, `income_type`—including `Pensioner`, and `employment_days`) can act as proxies. No group-level fairness evaluation has been conducted (marked **LATER – NOT PART OF INITIAL MVP**).
8. **SHAP interpretation limits:** SHAP values explain the uncalibrated raw log-odds (`decision_function`), not the calibrated probability, and reflect model contributions across correlated inputs—never causation.
9. **Currency & unit ambiguity:** Amounts have no documented currency (never assume INR).
10. **Serialization safety:** The Joblib bundle must only be loaded after verifying its SHA-256 hash against the trusted record, from a read-only mount, on matching library versions.
