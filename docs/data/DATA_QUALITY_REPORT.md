# CreditPulse – Data Quality Report (Phase 3, Batch 1)

**Status:** Approved (Phase 3, Batch 1; rules finalized 2027-01-02).
**Reproduced by:** `python -m ml.data.profile_data` (read-only on `data/raw/application_train.csv`).
**Scope:** Cash loans only (`NAME_CONTRACT_TYPE == "Cash loans"`, **278,232** rows). No preprocessing or model training has been performed.

---

## 1. Stratified Split and Class Balance

Split performed via `ml.data.loader.load_and_split_cash_loans` (stratified 70/15/15 on `TARGET`, `random_state=42`):

| Partition | Rows | Share | `TARGET = 0` | `TARGET = 1` | Positive rate |
|---|---:|---:|---:|---:|---:|
| **Train** | 194,762 | 70.00% | 178,507 | 16,255 | **8.346%** |
| **Validation** | 41,735 | 15.00% | 38,252 | 3,483 | **8.346%** |
| **Test** | 41,735 | 15.00% | 38,252 | 3,483 | **8.346%** |
| **Total (cash loans)** | **278,232** | **100.00%** | **255,011** | **23,221** | **8.346%** |

- **Class imbalance:** ~11:1 negative-to-positive ratio. Accuracy alone is uninformative (predicting all `0` achieves 91.65%).
- **Integrity:** 0 duplicate `SK_ID_CURR` values, 0 missing `TARGET` values, 0 overlap between splits.
- **Leakage rule:** Section 6 (`TARGET` relationships) uses **training rows only** (194,762). Validation and test partitions were not inspected for `TARGET` relationships.

---

## 2. Missing Values

| Column | Cash subset missing (of 278,232) | Train missing (of 194,762) | Notes |
|---|---:|---:|---|
| `OCCUPATION_TYPE` | 88,800 (31.92%) | 62,058 (31.86%) | Informative missingness (likely "Not stated" / pensioners); keep as own category |
| `DAYS_EMPLOYED` (after `365243` → missing) | 52,008 (18.69%) | 36,439 (18.71%) | 0 raw nulls; placeholder `365243` treated as missing + indicator |
| `AMT_ANNUITY` | 12 (0.004%) | 6 (0.003%) | Also causes 12 nulls in `payment_to_income_ratio` and `implied_loan_term` (6 in train) |
| All other 7 entered columns | 0 (0.000%) | 0 (0.000%) | Complete |

---

## 3. Invalid and Placeholder Values

| Check | Cash subset result | Finding |
|---|---|---|
| `AMT_INCOME_TOTAL <= 0` | 0 | All strictly positive (min 25,650.00) |
| `AMT_CREDIT <= 0` | 0 | All strictly positive (min 45,000.00) |
| `AMT_ANNUITY <= 0` | 0 | All strictly positive (min 1,615.50) |
| `DAYS_EMPLOYED == 365243` | 52,008 (18.69%) | Known placeholder (51,993 Pensioners + 15 Unemployed); converted to missing + `employment_days_missing = 1` |
| `DAYS_EMPLOYED > 0` (excluding `365243`) | 0 | No other positive (future) employment durations |
| `DAYS_EMPLOYED == 0` | 2 (1 in train) | Valid boundary (started employment on application day) |
| Valid `DAYS_EMPLOYED` range | -17,912 to 0 days | Up to ~49.0 years of employment; plausible |

---

## 4. Outliers (Numeric Features and Derived Ratios)

Distribution summary on the **training split** (n = 194,762; cash-subset quantiles are nearly identical):

| Feature | Min | p01 | Median | p95 | p99 | p99.9 | Max | > 1.5×IQR fence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `AMT_INCOME_TOTAL` | 26,100 | 45,000 | 153,000 | 337,500 | 450,000 | 900,000 | **117,000,000** | 8,657 (4.44%) |
| `AMT_CREDIT` | 45,000 | 76,410 | 542,133 | 1,350,000 | 1,886,850 | 2,517,300 | 4,050,000 | 4,362 (2.24%) |
| `AMT_ANNUITY` | 1,615.5 | 6,066 | 26,086.5 | 53,464.5 | 71,095.5 | 109,917 | 258,025.5 | 4,580 (2.35%) |
| `loan_to_income_ratio` | 0.005 | 0.600 | 3.504 | 9.431 | 13.333 | 19.967 | **49.227** (84.74 full) | – |
| `payment_to_income_ratio` | 0.0002 | 0.044 | 0.172 | 0.361 | 0.490 | 0.742 | **1.571** (1.88 full) | – |
| `implied_loan_term` | 8.037 | 8.427 | 20.677 | 34.892 | 37.805 | 37.917 | 45.305 | – |

- **Key outlier finding:** `AMT_INCOME_TOTAL` reaches 117,000,000 (130× the 99.9th percentile of 900,000). This is almost certainly a data-entry error or extreme outlier that will heavily distort linear models (Logistic Regression) and ratios (`loan_to_income_ratio` drops near 0.005).
- `AMT_CREDIT`, `AMT_ANNUITY`, and `implied_loan_term` are right-skewed but bounded within plausible lending ranges.

---

## 5. Rare Categories

Counts on the **training split** (n = 194,762) and full cash subset (n = 278,232):

| Column | Rare category | Train count | Train share | Cash subset count |
|---|---|---:|---:|---:|
| `NAME_INCOME_TYPE` | `Maternity leave` | **2** | 0.001% | 2 |
| `NAME_INCOME_TYPE` | `Unemployed` | **9** | 0.005% | 15 |
| `NAME_INCOME_TYPE` | `Student` | **12** | 0.006% | 15 |
| `NAME_EDUCATION_TYPE` | `Academic degree` | **95** | 0.049% | 146 |
| `OCCUPATION_TYPE` | `IT staff` | 303 | 0.156% | 420 |
| `OCCUPATION_TYPE` | `HR staff` | 328 | 0.168% | 478 |
| `OCCUPATION_TYPE` | `Realty agents` | 470 | 0.241% | 675 |
| `NAME_HOUSING_TYPE` | `Co-op apartment` | 716 | 0.368% | 994 |

The three ultra-rare `NAME_INCOME_TYPE` labels (`Maternity leave`, `Unemployed`, `Student`) have tiny sample sizes (2–12 rows in train), producing unstable `TARGET` rates (100%, 55.6%, 0%). `Academic degree` has only 95 rows in train (3 positives).

---

## 6. Relationships With `TARGET` (Training Split Only, n = 194,762)

Training base rate (`TARGET = 1`): **8.35%**. These are descriptive associations only (not causal claims).

- **Employment length (`employment_days`)** shows the strongest monotonic pattern: shortest quintile (0–629 days) has **11.76%** `TARGET = 1` vs **5.38%** in the longest quintile (> 3,713 days).
- **Employment-missing indicator (`no_employment_date`):** `True` (almost all pensioners) has **5.46%** `TARGET = 1` vs **9.01%** when `False`.
- **Income type (possible proxy):** `Working` **9.94%**, `Commercial associate` **7.85%**, `State servant` **6.06%**, `Pensioner` **5.45%**. *(Rare categories: Maternity leave 100% [2/2], Unemployed 55.56% [5/9], Student 0% [0/12] — too small to interpret.)*
- **Education (possible proxy):** `Lower secondary` **10.69%**, `Secondary / secondary special` **9.15%**, `Incomplete higher` **8.90%**, `Higher education` **5.70%**, `Academic degree` **3.16%** [3/95].
- **Housing (possible proxy):** `Rented apartment` **12.56%**, `With parents` **12.42%**, `Municipal apartment` **8.88%**, `House / apartment` **8.06%**, `Co-op apartment` **7.54%**, `Office apartment` **6.15%**.
- **Occupation (possible proxy):** ranges from `Low-skill Laborers` (**17.70%**), `Waiters/barmen staff` (**12.65%**), `Drivers` (**11.71%**), `Laborers` (**10.98%**) down to `Managers` (**6.57%**), `<MISSING>` (**6.61%**), and `Accountants` (**5.04%**).
- **Asset flags:** `FLAG_OWN_CAR` `N` **8.77%** vs `Y` **7.51%**; `FLAG_OWN_REALTY` `N` **8.52%** vs `Y` **8.27%** (very weak univariate separation).
- **Amounts & ratios:** non-linear (inverted-U) patterns for `loan_amount` (peak **10.29%** in mid-quintiles, lowest **6.13%** in top quintile) and `implied_loan_term` (peak **10.77%** in 19.1–23.5 periods, dropping to **6.45%** above 23.5). `payment_to_income_ratio` rises mildly from **7.55%** (lowest quintile) to **8.81%** (4th quintile).

---

## 7. Approved Preprocessing Rules (To Be Applied in Phase 4, Fitted on Training Split Only)

No preprocessing or row deletion has been applied in Batch 1. The following rules are **approved** for Phase 4 implementation:

| Topic | Approved rule (fitted on **training split only**) | Reason |
|---|---|---|
| **Outliers (amounts & ratios)** | **Do not drop rows.** Calculate `loan_to_income_ratio`, `payment_to_income_ratio`, and `implied_loan_term` from **raw values first**, then cap (winsorize) `income_total`, `loan_amount`, `loan_annuity`, `loan_to_income_ratio`, and `payment_to_income_ratio` at the training **99.5th percentile**. Apply `log1p` to skewed amounts for **Logistic Regression only** | Preserves true ratio semantics before capping, protects Logistic Regression from the 117M income outlier without discarding real records or leaking test statistics, and keeps tree inputs untransformed by log |
| **Rare categories** | Inside the preprocessing pipeline only (database keeps original labels untouched): group `income_type` categories with **< 100 training rows** into `"Other"` (`Maternity leave` [2], `Unemployed` [9], `Student` [12]), and merge `Academic degree` (95) into `Higher education` for `education_type`. All 18 occupations (min 303 in train) and all 6 housing types (min 716 in train) remain separate; unseen live categories map safely to `"Other"` | Prevents high-variance coefficients on tiny categories while using domain-sensible grouping for `Academic degree` |
| **Missing `AMT_ANNUITY` (6 rows in train)** | Impute with the **training median** inside the pipeline (live API always requires `loan_annuity`) | Keeps all rows consistent with the 70/15/15 split and handles any missing value safely |
