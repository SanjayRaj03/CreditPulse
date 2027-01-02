# CreditPulse – Data Dictionary (MVP)

**Status:** Phase 3 / Batch 1 – Draft for review.
**Source inspected (read-only):** `data/raw/application_train.csv` and `data/raw/HomeCredit_columns_description.csv`.
**Population:** Cash loans only (`NAME_CONTRACT_TYPE == "Cash loans"`, **278,232** of 307,511 rows).
**Currency:** Not documented by the dataset provider. Amounts are in **dataset units**; **never assume INR** or any other currency.

---

## 1. Identifier, Filter and Target Columns (Not Model Features)

| Dataset column | Official description (verbatim) | Raw dtype | DB / API field | Role in CreditPulse |
|---|---|---|---|---|
| `SK_ID_CURR` | ID of loan in our sample | `int64` | Not stored in app DB | Row identifier in offline ML pipeline; verified 0 duplicates in cash-loan subset |
| `NAME_CONTRACT_TYPE` | Identification if loan is cash or revolving | `str` (`object` in pandas 2.x) | Not accepted in MVP | Filter only (`"Cash loans"` kept; 29,279 `"Revolving loans"` excluded). Constant in subset, not a model feature |
| `TARGET` | Target variable (1 - client with payment difficulties: he/she had late payment more than X days on at least one of the first Y installments of the loan in our sample, 0 - all other cases) | `int64` | Not entered by analyst | Supervised label in offline training/evaluation. **X, Y and prediction horizon are not documented.** Never relabel as "12-month default" |

---

## 2. Canonical Feature Mapping (14 Approved MVP Features)

Every model feature maps cleanly across three layers: the raw dataset column(s), the database/API field(s) in `financial_profiles`, and the canonical model feature name used by the shared feature module and stored in `prediction_explanations.feature_name`.

### A. Entered Features (9)

| # | Dataset column | DB & API field | Canonical model feature | Raw dtype | DB / API type & rule | Missing in cash subset (of 278,232) | Proxy flag |
|---|---|---|---|---|---|---|---|
| 1 | `AMT_INCOME_TOTAL` | `income_total` | `income_total` | `float64` | `numeric` (> 0, max 2 decimals, required) | 0 (0.000%) | – |
| 2 | `AMT_CREDIT` | `loan_amount` | `loan_amount` | `float64` | `numeric` (> 0, max 2 decimals, required) | 0 (0.000%) | – |
| 3 | `AMT_ANNUITY` | `loan_annuity` | `loan_annuity` | `float64` | `numeric` (> 0, max 2 decimals, required at entry) | 12 (0.004%) | – |
| 4 | `NAME_INCOME_TYPE` | `income_type` | `income_type` | `str` | `varchar`, one of 7 original labels (required) | 0 (0.000%) | Possible proxy |
| 5 | `NAME_EDUCATION_TYPE` | `education_type` | `education_type` | `str` | `varchar`, one of 5 original labels (required) | 0 (0.000%) | Possible proxy |
| 6 | `NAME_HOUSING_TYPE` | `housing_type` | `housing_type` | `str` | `varchar`, one of 6 original labels (required) | 0 (0.000%) | Possible proxy |
| 7 | `FLAG_OWN_REALTY` | `owns_realty` | `owns_realty` | `str` (`Y`/`N`) | `boolean` (required) | 0 (0.000%) | – |
| 8 | `FLAG_OWN_CAR` | `owns_car` | `owns_car` | `str` (`Y`/`N`) | `boolean` (required) | 0 (0.000%) | – |
| 9 | `OCCUPATION_TYPE` | `occupation_type` | `occupation_type` | `str` | `varchar`, **nullable**, one of 18 original labels | 88,800 (31.916%) | Possible proxy |

### B. Calculated Features (5)

These are **never stored** on `financial_profiles` and **never accepted** from API clients. They are calculated by the shared feature module and stored in `predictions.input_snapshot`.

| # | Dataset source column(s) | DB & API input field(s) | Canonical model feature | Calculation & convention | Missing in cash subset |
|---|---|---|---|---|---|
| 10 | `DAYS_EMPLOYED` | `employment_start_date` (nullable `date`) + `no_employment_date` (`boolean`) | `employment_days` | **Dataset:** `abs(DAYS_EMPLOYED)` when `!= 365243`, else missing (`NaN`). **App:** `(assessment_date_utc - employment_start_date).days` when `no_employment_date = false`, else `NaN`. Non-negative days before application. Placeholder `365243` is never stored in DB | 52,008 (18.692%) after converting `365243` to missing |
| 11 | `DAYS_EMPLOYED` | `no_employment_date` (`boolean`) | `employment_days_missing` | `1` if `DAYS_EMPLOYED == 365243` (or missing) / `no_employment_date = true`; else `0` | 0 (0.000%) |
| 12 | `AMT_CREDIT`, `AMT_INCOME_TOTAL` | `loan_amount`, `income_total` | `loan_to_income_ratio` | `loan_amount / income_total` | 0 (0.000%) |
| 13 | `AMT_ANNUITY`, `AMT_INCOME_TOTAL` | `loan_annuity`, `income_total` | `payment_to_income_ratio` | `loan_annuity / income_total` | 12 (0.004%) |
| 14 | `AMT_CREDIT`, `AMT_ANNUITY` | `loan_amount`, `loan_annuity` | `implied_loan_term` | `loan_amount / loan_annuity` (in payment periods; **do not label as "months"** because the period unit is undocumented) | 12 (0.004%) |

---

## 3. Official Descriptions of Source Columns

Taken verbatim from `data/raw/HomeCredit_columns_description.csv`:

| Dataset column | Official description | Special note |
|---|---|---|
| `AMT_INCOME_TOTAL` | Income of the client | – |
| `AMT_CREDIT` | Credit amount of the loan | – |
| `AMT_ANNUITY` | Loan annuity | – |
| `NAME_INCOME_TYPE` | Clients income type (businessman, working, maternity leave,…) | – |
| `NAME_EDUCATION_TYPE` | Level of highest education the client achieved | – |
| `NAME_HOUSING_TYPE` | What is the housing situation of the client (renting, living with parents, ...) | – |
| `FLAG_OWN_REALTY` | Flag if client owns a house or flat | – |
| `FLAG_OWN_CAR` | Flag if the client owns a car | – |
| `OCCUPATION_TYPE` | What kind of occupation does the client have | – |
| `DAYS_EMPLOYED` | How many days before the application the person started current employment | Time only relative to the application |

---

## 4. Verified Allowed Categorical Values (Cash-Loans Subset)

The database stores these **original dataset labels** unchanged (enforced by database checks). Any rare-category grouping happens inside the ML preprocessing pipeline only.

- **`income_type` (`NAME_INCOME_TYPE`, 7 values):** `Working`, `Commercial associate`, `Pensioner`, `State servant`, `Student`, `Unemployed`, `Maternity leave`. *(Note: `Businessman` appeared 10 times in revolving loans and 0 times in cash loans.)*
- **`education_type` (`NAME_EDUCATION_TYPE`, 5 values):** `Secondary / secondary special`, `Higher education`, `Incomplete higher`, `Lower secondary`, `Academic degree`.
- **`housing_type` (`NAME_HOUSING_TYPE`, 6 values):** `House / apartment`, `With parents`, `Municipal apartment`, `Rented apartment`, `Office apartment`, `Co-op apartment`.
- **`owns_realty` / `owns_car` (`FLAG_OWN_REALTY` / `FLAG_OWN_CAR`):** Dataset `Y` → `true`, `N` → `false`.
- **`occupation_type` (`OCCUPATION_TYPE`, 18 values + `null` for not stated):**
  `Accountants`, `Cleaning staff`, `Cooking staff`, `Core staff`, `Drivers`, `HR staff`, `High skill tech staff`, `IT staff`, `Laborers`, `Low-skill Laborers`, `Managers`, `Medicine staff`, `Private service staff`, `Realty agents`, `Sales staff`, `Secretaries`, `Security staff`, `Waiters/barmen staff`.

---

## 5. Application-Only Identification Fields (Not in Dataset)

| DB & API field | Table | Rule |
|---|---|---|
| `customer_ref` | `customers` | Required, unique borrower reference |
| `full_name` | `customers` | Required; **fictional names only** in MVP |
| `employment_start_date`, `no_employment_date` | `financial_profiles` | Exactly one provided: a non-future UTC date (`no_employment_date = false`), or `no_employment_date = true` with null date |

## 6. Explicitly Excluded Dataset Columns

Excluded by approved design: `EXT_SOURCE_1`, `EXT_SOURCE_2`, `EXT_SOURCE_3`, `CODE_GENDER`, `DAYS_BIRTH` (age), `NAME_FAMILY_STATUS`, `CNT_FAM_MEMBERS`, `CNT_CHILDREN`, and all remaining columns of `application_train.csv` not listed above (unavailable to an analyst or proxy/location fields).
