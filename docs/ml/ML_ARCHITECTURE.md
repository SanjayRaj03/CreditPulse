# CreditPulse – Machine Learning Architecture

**Status:** Approved (Phase 2, Batch 4; amended 2027-01-02). Design only: no code, no training, **no results yet**.
**Data:** Home Credit `application_train.csv`, **cash loans only** (278,232 rows; `TARGET = 1` is 8.35%), 14 approved features (`DATASET_SELECTION.md`).
**Target:** `TARGET` exactly as defined by Home Credit ("payment difficulties"). Probabilities mean this, not "12-month default".
**Fits the approved architecture:** offline training, in-process inference, stored SHAP, versioned artifacts (`SYSTEM_ARCHITECTURE.md`, `DATABASE_DESIGN.md`).

## 1. Pipeline Overview
```mermaid
flowchart LR
    RAW["Raw file (data/raw/, read-only)"] --> F["Cash-loan filter + shared feature code"]
    F --> S["Stratified split: train / validation / test"]
    S --> TR["Fit preprocessing + models on TRAIN (tuning by cross-validation inside TRAIN only)"]
    TR --> CMP["Compare models on VALIDATION"]
    CMP --> CAL["Calibrate + choose thresholds on VALIDATION"]
    CAL --> TEST["One final check on TEST"]
    TEST --> ART["Versioned artifact folder + model_versions row"]
    ART --> API["API loads artifact at startup"]
```

## 2. Data Split
| Item | Decision | Reason | Alternative / trade-off |
|---|---|---|---|
| Method | **Stratified** random split on `TARGET`, **random seed 42** | Each part keeps the same ~8.35% positive rate | Time-based split is better for drift but the file has **no application date**, so it is impossible. Real-world performance over time is unknown |
| Proportions | **70% train / 15% validation / 15% test** (decided) | Enough positives in each part (final counts reported after the split) | 60/20/20 gives steadier estimates but less training data |
| Test set | Used **once**, after all choices are final | Gives an honest final estimate | Any tuning on test invalidates it |
| Duplicates | `SK_ID_CURR` is unique, so no borrower appears in two parts | Avoids leakage | – |
| Saved | Seed, split sizes and positive counts stored in model metadata | Reproducibility | – |

## 3. Preprocessing (fitted on training data only)
Every value learned (medians, category counts, caps) is computed from the **training part only**, then applied unchanged to validation, test and live predictions.

| Problem | Treatment | Notes |
|---|---|---|
| Missing `AMT_ANNUITY` (12 rows; 6 in train) | **Impute with training median** (approved) | Training data only: live entries always include the annuity (required at entry) |
| `DAYS_EMPLOYED` = 365243 | Converted to **missing**; indicator feature set to 1 | Approved decision. Live input with no employment date takes the same path |
| Missing employment length | Tree models may handle missing values natively; Logistic Regression uses a training-median fill. The indicator keeps the "was missing" signal | Choice decided by validation results |
| Missing `OCCUPATION_TYPE` (31.92%) | Own category, "Not stated" | Needs no fitting; missing is informative, not an error |
| Rare categories (`NAME_INCOME_TYPE`, `NAME_EDUCATION_TYPE`) | **Approved:** group `income_type` categories with **< 100 training rows** into `"Other"` (`Maternity leave`, `Unemployed`, `Student`); merge `Academic degree` into `Higher education` inside the pipeline. The database keeps original values | All 18 occupations (min 303) and 6 housing types (min 716) stay separate; unseen live categories map to `"Other"` |
| Outliers (for example income up to 117,000,000) | **Approved:** do not drop rows. Compute ratios from **raw values first**, then cap amounts and ratios at the **training 99.5th percentile**. Apply `log1p` to skewed amounts for **Logistic Regression only** | Trees receive capped values without `log1p`; Logistic Regression gets capped + `log1p` + scaling |
| Encoding and scaling | One-hot for categories; scaling only for Logistic Regression | Fitted on train |

**Leakage rule:** preprocessing and model are one pipeline object fitted by one call on the training part. Validation and test data never influence it.

## 4. Models and Comparison
| Model | Role | Note |
|---|---|---|
| Logistic Regression | **Baseline**; easy to explain and well calibrated | Needs scaling and outlier care |
| Decision Tree | Simple reference | Usually weaker and unstable |
| Random Forest | Tree ensemble | Probabilities often need calibration |
| Gradient boosting (scikit-learn implementation and/or XGBoost) | Likely strongest on tabular data | Kept only if it clearly beats simpler models (tech stack decision) |

Hyperparameters are tuned with **cross-validation inside the training set only**. The validation and test parts are never used for tuning. The validation set is then used to compare the tuned models and choose one, and the test set is used once at the end. The chosen model is the best on validation metrics *and* acceptable for explainability; a tiny gain does not justify a complex model. All runs are saved to result files (MLflow is LATER). **No performance numbers exist yet.**

## 5. Metrics
| Metric | Why |
|---|---|
| **ROC-AUC** | Ranking quality; can look good on imbalanced data |
| **PR-AUC** | More informative with 8.35% positives (compare against that base rate) |
| **Precision, recall, F1** | At chosen thresholds, not only at 0.5 |
| **Confusion matrix** | Shows counts behind those values |
| **Calibration curve and Brier score** | Tests whether predicted probabilities match observed rates |
| Accuracy | Reported but never used alone (always predicting 0 would score about 91.7%) |

## 6. Class Imbalance and Probabilities
- Class weights or resampling (for example SMOTE) can improve recall but **distort probabilities**: outputs no longer mean "chance of TARGET = 1".
- **Default:** no resampling. Experiments with class weights are allowed as comparisons.
- Because the app shows a probability, the final model is **calibrated** on validation data that keeps the true class ratio. This restores meaningful probabilities even if weighting was used.
- **Calibration method** (sigmoid or isotonic) is compared using **cross-validation within the validation set**: the chosen model (already fitted on train) scores the validation rows; the calibrator is fitted on some validation folds and judged on the held-out fold (calibration curve, Brier score, log loss), repeated over all folds. The better method is then fitted once on the whole validation set for the final model. The number of folds is unresolved. Limit: the probability is only valid for a population like the training data.

## 7. Risk Thresholds
- Two thresholds create Low, Medium and High categories; they are **not** approve/reject cut-offs.
- **Method:** on the validation set with **calibrated** probabilities, produce a table (threshold → share of borrowers flagged, precision, recall, counts). Thresholds are then chosen from this table using business considerations, such as how many borrowers analysts can review.
- **Not decided:** the values, and the cost of a missed risky borrower versus a wrongly flagged one (unknown). Therefore the thresholds are Admin-configurable (`system_settings`), with recommended starting values written in the model metadata **after** validation. Until a validated model exists, any seeded thresholds are labelled **placeholders** (see the release script in `DATABASE_DESIGN.md`).
- Validation data is used for calibration and threshold choice, so its results are slightly optimistic. Only the untouched test set gives the final report.
- The stored thresholds must satisfy `threshold_medium < threshold_high`.

## 8. Explainability (SHAP)
| Question | Decision |
|---|---|
| What is explained? | The model's **raw output before calibration**, in that model's own unit (table below), **not the calibrated probability** |
| Why? | Calibration is a non-linear adjustment afterwards, so SHAP bars would not add up to the displayed probability. Explaining it directly (model-agnostic SHAP) is slow and approximate |
| Consequence | UI shows direction (raises or lowers risk) and relative size, **not** "+3 percentage points". Displayed probability is calibrated; bars are in the model's raw unit. Calibration by sigmoid or isotonic is monotonic (isotonic may be flat in places), so a higher raw score never gives a lower probability |
| Granularity | **Per original approved feature**: one-hot columns (and any grouped rare categories) are summed back into one value for the feature |
| Stored | One value per feature plus the base value, as in `DATABASE_DESIGN.md`, **and the unit** (recorded in the model metadata file and in `model_versions.shap_unit`) |
| Additivity test | Base value plus the sum of SHAP values must match **that model's own output in its own unit**, using the table below. The test is written per model type |
| Wording | "Model contribution", never "cause" |
| Caveat | Income, credit and the ratios are correlated, so credit is shared among them |

**SHAP output unit by candidate model** (expected from the SHAP library's behaviour; **each must be confirmed by the additivity test** on the exact library versions before use, and none is assumed):
| Model | Expected SHAP unit | Additivity test compares with |
|---|---|---|
| Logistic Regression | Log-odds (the linear score) | The model's decision function |
| Gradient boosting (XGBoost or scikit-learn) | Log-odds (raw margin), with the tree explainer's default | The model's raw margin output |
| Random Forest | **Probability units** (tree averages of class fractions), not log-odds | The forest's predicted probability before calibration |
| Decision Tree | **Probability units** (leaf class fraction), not log-odds | The tree's predicted probability before calibration |

Because units differ, SHAP values from different model types are never compared with each other. For Random Forest and Decision Tree, the explained value is itself an uncalibrated probability, and it still differs from the displayed calibrated probability.

## 9. Versioning and Artifacts
Each model version gets its own folder, referenced by `model_versions`:
- One **Joblib** file holding the fitted preprocessing, model and calibrator together;
- A metadata file: version label, feature list, target definition, training population, seed (42), split sizes, library versions, **SHAP output unit**, validation and test metrics, recommended starting thresholds;
- A SHA-256 hash of the Joblib file (stored in the database).

**Security and safety rules:** Joblib files can run code when loaded, so the API loads **only files produced by our own pipeline**, verifies the hash first, and is never given user-uploaded models. The artifact folder is mounted **read-only for the API**; only the offline training pipeline can write to it. Joblib files are tied to library versions; the runtime environment must match the recorded versions (pinned on **Python 3.13**, verified in Phase 4.1). Only one version is active; the release script described in `DATABASE_DESIGN.md` activates it (after the hash check) and writes an audit entry.

## 10. Same Feature Code for Training and Prediction
- **One shared feature module** converts the approved entered inputs into model features (employment length, the indicator and the three ratios). **Both** the training pipeline and the API call it. Nothing is re-implemented in the backend.
- Training data are first mapped to the same input form as the app. Main difference: the dataset stores employment length as days (negative), while the app enters a start date and calculates days before the assessment date. The module uses one sign and unit convention for both.
- **Parity test:** a set of records is run through both paths and must give identical features. Tests also cover: 365243, empty occupation, unseen category, division safety.
- The API validates input before the module (Pydantic) and never trains.

## 11. Unresolved
- Fill method for missing `employment_days` (tree native vs training median for Logistic Regression).
- Number of cross-validation folds (tuning and calibration).
- Threshold values; cost ratio.
- Which models beat the baseline (results unknown).
- Canonical names of the 14 features (defined in the Phase 3 data dictionary).
- Package layout of the shared module (Phase 4).
- Fairness checks across groups are LATER; only documentation in MVP.
