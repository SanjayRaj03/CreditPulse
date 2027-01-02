# CreditPulse – Calibration & Risk Threshold Analysis (Phase 4, Batch 3 – Part 1)

**Status:** Phase 4 / Batch 3 (Part 1) – Real validation results awaiting your calibration and threshold approval.
**Model:** Approved `HistGradientBoostingClassifier` (`learning_rate=0.05, max_iter=300, max_leaf_nodes=15, min_samples_leaf=150, random_state=42`, fitted once on the training split, `n = 194,762`).
**Reproduced by:** `python -m ml.evaluation.calibration`
**Scope rules enforced:** Validation split only (`n = 41,735`; 3,483 positives = `8.346%`). **Test split untouched.** No release artifact saved.

---

## 1. Calibration Comparison (5-Fold Stratified CV Within Validation)

Using `decision_function` (raw log-odds) on the validation set, Sigmoid (Platt scaling) and Isotonic calibration were evaluated via **5-fold stratified cross-validation inside the validation set** (out-of-fold probabilities across all 41,735 rows):

| Method | **Brier score** | **Log loss** | **ECE (10 quantile bins)** | ROC-AUC | PR-AUC | Mean prob | Prob range |
|---|---:|---:|---:|---:|---:|---:|---|
| Uncalibrated (native HGB) | 0.073071 | 0.267759 | 0.004980 | 0.6967 | 0.1809 | 0.0835 | `[0.0053, 0.4622]` |
| **Sigmoid (Platt scaling)** | **0.073041** | **0.267602** | **0.002601** | 0.6966 | 0.1808 | 0.0835 | `[0.0037, 0.5248]` |
| Isotonic regression | 0.073155 | 0.269735 | 0.002185 | 0.6936 | 0.1754 | 0.0835 | `[0.0000, 1.0000]` |

### Recommended Calibration Method: **Sigmoid (Platt scaling)**
- Achieves the **lowest out-of-fold Brier score** (`0.073041`) and **lowest log loss** (`0.267602`), beating both uncalibrated HGB and isotonic regression.
- Nearly halves the 10-bin Expected Calibration Error relative to uncalibrated HGB (`0.00498` → `0.00260`), specifically fixing uncalibrated under-prediction in the highest-risk decile (`0.2060` predicted vs `0.2207` observed → `0.2216` predicted vs `0.2209` observed).
- Avoids isotonic regression's tail overfitting (`[0.0000, 1.0000]` extremes), higher log loss (`0.269735`), and step-function ties that degraded ranking (`ROC-AUC` dropped from `0.6967` to `0.6936`, `PR-AUC` from `0.1809` to `0.1754`).
- Strictly monotonic, preserving exact ordering with raw log-odds SHAP direction.

---

## 2. 10-Bin Quantile Calibration Curves (Out-of-Fold on Validation)

Each decile contains ~4,173–4,174 validation borrowers sorted by predicted probability:

| Decile | Uncalibrated: Pred vs Obs (\|Gap\|) | **Sigmoid: Pred vs Obs (\|Gap\|)** | Isotonic: Pred vs Obs (\|Gap\|) |
|---:|---|---|---|
| 1 (lowest) | 0.0255 vs 0.0247 (0.0008) | **0.0220 vs 0.0256 (0.0036)** | 0.0225 vs 0.0247 (0.0022) |
| 2 | 0.0389 vs 0.0345 (0.0044) | **0.0350 vs 0.0326 (0.0025)** | 0.0332 vs 0.0367 (0.0035) |
| 3 | 0.0478 vs 0.0429 (0.0049) | **0.0441 vs 0.0446 (0.0005)** | 0.0435 vs 0.0438 (0.0003) |
| 4 | 0.0555 vs 0.0470 (0.0086) | **0.0521 vs 0.0455 (0.0065)** | 0.0490 vs 0.0489 (0.0001) |
| 5 | 0.0637 vs 0.0635 (0.0002) | **0.0607 vs 0.0640 (0.0033)** | 0.0609 vs 0.0623 (0.0014) |
| 6 | 0.0733 vs 0.0673 (0.0059) | **0.0709 vs 0.0676 (0.0033)** | 0.0672 vs 0.0633 (0.0039) |
| 7 | 0.0856 vs 0.0853 (0.0003) | **0.0843 vs 0.0853 (0.0010)** | 0.0857 vs 0.0887 (0.0030) |
| 8 | 0.1043 vs 0.1088 (0.0045) | **0.1049 vs 0.1090 (0.0042)** | 0.1090 vs 0.1095 (0.0005) |
| 9 | 0.1346 vs 0.1399 (0.0053) | **0.1391 vs 0.1395 (0.0004)** | 0.1415 vs 0.1387 (0.0027) |
| 10 (highest) | 0.2060 vs 0.2207 (**0.0148**) | **0.2216 vs 0.2209 (0.0007)** | 0.2224 vs 0.2181 (0.0043) |

---

## 3. Threshold Table (Out-of-Fold Sigmoid-Calibrated Probabilities, n = 41,735)

| Threshold | Flagged count | Flagged % | Precision | Recall | F1 | TN | FP | FN | TP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.04 | 33,392 | 80.01% | 0.0970 | 0.9302 | 0.1757 | 8,100 | 30,152 | 243 | 3,240 |
| 0.05 | 28,143 | 67.43% | 0.1067 | 0.8625 | 0.1900 | 13,113 | 25,139 | 479 | 3,004 |
| 0.06 | 23,217 | 55.63% | 0.1185 | 0.7901 | 0.2061 | 17,787 | 20,465 | 731 | 2,752 |
| **0.08** | **15,726** | **37.68%** | **0.1435** | **0.6477** | **0.2349** | 24,782 | 13,470 | 1,227 | 2,256 |
| 0.10 | 11,185 | 26.80% | 0.1647 | 0.5289 | 0.2512 | 28,909 | 9,343 | 1,641 | 1,842 |
| 0.12 | 8,179 | 19.60% | 0.1813 | 0.4258 | 0.2543 | 31,556 | 6,696 | 2,000 | 1,483 |
| **0.15** | **5,192** | **12.44%** | **0.2082** | **0.3104** | **0.2492** | 34,141 | 4,111 | 2,402 | 1,081 |
| 0.18 | 3,286 | 7.87% | 0.2334 | 0.2202 | 0.2266 | 35,733 | 2,519 | 2,716 | 767 |
| 0.20 | 2,366 | 5.67% | 0.2515 | 0.1708 | 0.2035 | 36,481 | 1,771 | 2,888 | 595 |
| 0.25 | 1,020 | 2.44% | 0.2804 | 0.0821 | 0.1270 | 37,518 | 734 | 3,197 | 286 |
| 0.30 | 334 | 0.80% | 0.3413 | 0.0327 | 0.0597 | 38,032 | 220 | 3,369 | 114 |

*Optimism caveat:* Because the validation set is used for both calibration comparison and threshold exploration, these figures may be slightly optimistic. Only the untouched test split (evaluated once in Batch 3, Part 2) provides an unbiased final estimate.

---

## 4. Suggested Starting Risk Thresholds – Awaiting Your Decision

These thresholds create Low / Medium / High **decision-support** bands (never approve/reject cut-offs) and remain Admin-configurable in `system_settings`. False-positive vs false-negative business costs are unknown, so these are starting proposals grounded in validation rates and analyst review workload:

### Primary Proposal: **`threshold_medium = 0.08`**, **`threshold_high = 0.15`**

| Band | Probability range | Validation borrowers | Share of portfolio | Observed `TARGET=1` rate | Lift vs base rate (8.35%) | Share of all positives |
|---|---|---:|---:|---:|---:|---:|
| **Low** | `< 0.08` | 26,009 | 62.32% | 4.72% | 0.57× | 35.23% |
| **Medium** | `[0.08, 0.15)` | 10,534 | 25.24% | 11.15% | 1.34× | 33.74% |
| **High** | `>= 0.15` | 5,192 | 12.44% | 20.82% | **2.50×** | 31.04% |

**Why `0.08` and `0.15`:**
- **`0.08` (Medium cut-off):** sits right at the `8.35%` dataset base rate, giving a clear boundary between below-average risk (`4.72%` observed rate) and above-average risk (`11.15%` in Medium, `20.82%` in High). Medium + High together capture **64.77%** of all payment-difficulty cases while keeping **62.32%** of borrowers in Low.
- **`0.15` (High cut-off):** flags the top **12.44%** of borrowers (roughly 1 in 8) with a **20.82%** observed rate (**2.50×** base rate) and captures **31.04%** of all positives.

### Tighter-Capacity Alternative: **`threshold_medium = 0.08`**, **`threshold_high = 0.18`**
- If an analyst team can only give deep manual review to ~8% of applications as High risk: High (`>= 0.18`) flags **7.87%** (`3,286` borrowers) with a **23.34%** observed rate (**2.80×** base rate), capturing **22.02%** of positives; Medium (`[0.08, 0.18)`) holds **29.81%** (`11.97%` observed rate).

*(Other options from the table, such as `0.10 / 0.18` or `0.10 / 0.20`, are equally easy to configure.)*

---

## 5. Recorded Model Limitation: `implied_loan_term` Dominance

In the Phase 4.2 SHAP sample check, `implied_loan_term` (`loan_amount / loan_annuity`) had the largest mean |SHAP| contribution (`0.330` log-odds) by a substantial margin over the next feature (`employment_days`, `0.240`). This must be recorded as a key limitation in the model card:

1. **Undocumented period unit & lender-pricing coupling:** Home Credit does not document the payment period unit of `AMT_ANNUITY` (cannot be labelled "months"), and `AMT_CREDIT / AMT_ANNUITY` blends loan duration with interest rate and lender fee structure.
2. **Sensitivity to product structure:** Relying heavily on one derived loan-structure ratio means predictions may degrade if applied to loans priced with different interest rates, fee structures, or repayment schedules than Home Credit's historical sample.
3. **Correlated inputs:** `loan_amount`, `loan_annuity`, and `implied_loan_term` are algebraically linked, so SHAP attributions are shared across correlated features and reflect model behaviour—never causation.
4. **Consequence of missing repayment history:** Because external scores (`EXT_SOURCE_1–3`) and credit-bureau / prior-repayment tables are excluded from the MVP, the model leans more heavily on loan-structure and employment signals.
