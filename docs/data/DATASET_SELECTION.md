# CreditPulse – Dataset Selection

**Status:** Approved (dataset documentation, a Phase 3 deliverable; the rest of Phase 3 is not started). Amended 2027-01-02. No model training done.
**Inspected:** read-only, on 2027-01-02. Raw files were not changed.
**Path:** `data/raw/` (not `ml/data/`)

## 1. Decision
| Item | Value |
|---|---|
| Selected dataset | Home Credit Default Risk, file `application_train.csv` |
| Official source | https://www.kaggle.com/competitions/home-credit-default-risk/data |
| Reason | Large, real-world consumer-lending data with a documented target |
| Alternative | UCI Default of Credit Card Clients (30,000 rows, credit-card payment default): smaller and simpler, but a different product and population |
| Trade-off | Home Credit is bigger and messier, and its population is not a perfect match for "personal loan applicants" (section 7) |
| **Training population (your decision)** | **Cash loans only** (`NAME_CONTRACT_TYPE = "Cash loans"`), the closest match to personal loans. Revolving loans are excluded from training and evaluation |

**Files present in `data/raw/`:** `application_train.csv` (166 MB) and `HomeCredit_columns_description.csv`. `application_test.csv` and the other tables are **not present**. `application_test.csv` has no target, so it could not be used to evaluate a model anyway.

## 2. Official Target Definition (unchanged)
- **Column:** `TARGET`
- **Official wording** (from `HomeCredit_columns_description.csv`): "Target variable (1 - client with payment difficulties: he/she had late payment more than X days on at least one of the first Y installments of the loan in our sample, 0 - all other cases)".
- **Not documented:** the values of X and Y, the observation window and the prediction horizon. We will not describe this as "12-month default" or plain "default".
- **UI wording:** "probability of payment difficulties, as defined by the Home Credit dataset", with the official definition linked.

## 3. Verified Facts
| Fact | Full file | **Cash loans subset (training population)** |
|---|---|---|
| Rows | 307,511 | **278,232** (90.48% of file) |
| Columns | 122 | 122 |
| Duplicate `SK_ID_CURR` | 0 | 0 |
| `TARGET = 0` | 282,686 (91.93%) | **255,011 (91.65%)** |
| `TARGET = 1` | 24,825 (8.07%) | **23,221 (8.35%)** |
| Missing `TARGET` | 0 | 0 |

- Revolving loans (29,279 rows) have a lower `TARGET = 1` rate, 5.48%, so mixing both types would blend two different populations. This supports the cash-only decision.
- Imbalance is about 1 in 12 in the subset, so accuracy alone is not a useful metric.

## 4. Proposed MVP Features (14) – Cash Loans Subset
Excluded by your decisions: `EXT_SOURCE_1-3`, `CODE_GENDER`, age (`DAYS_BIRTH`), family status, family size (`CNT_FAM_MEMBERS`), `CNT_CHILDREN`.
`NAME_CONTRACT_TYPE` is no longer a feature (it is constant in the subset). The app accepts cash-loan assessments only. Ratios and the indicator are **approved proposals, calculated from verified columns**, not dataset columns. Each feature will get three names in the Phase 3 `DATA_DICTIONARY.md` (dataset column, API/database field, model feature name); until then `DATABASE_DESIGN.md` and `API_DESIGN.md` are authoritative for the entered fields.

| # | Feature | Source column(s) | How obtained | Missing (of 278,232) | Notes |
|---|---|---|---|---|---|
| 1 | Income | `AMT_INCOME_TOTAL` | **Entered** | 0 (0.00%) | 25,650 to 117,000,000; outliers kept for now |
| 2 | Loan amount | `AMT_CREDIT` | **Entered** | 0 (0.00%) | 45,000 to 4,050,000 |
| 3 | Loan annuity (periodic payment) | `AMT_ANNUITY` | **Entered** | 12 (0.004%) | |
| 4 | Income type | `NAME_INCOME_TYPE` | **Entered** | 0 (0.00%) | 7 categories in subset; possible proxy (section 5). Rare: Student 15, Unemployed 15, Maternity leave 2 |
| 5 | Education level | `NAME_EDUCATION_TYPE` | **Entered** | 0 (0.00%) | 5 categories; possible proxy |
| 6 | Housing situation | `NAME_HOUSING_TYPE` | **Entered** | 0 (0.00%) | 6 categories; possible proxy |
| 7 | Owns property | `FLAG_OWN_REALTY` | **Entered** | 0 (0.00%) | Y/N |
| 8 | Owns car | `FLAG_OWN_CAR` | **Entered** | 0 (0.00%) | Y/N |
| 9 | Occupation | `OCCUPATION_TYPE` | **Entered** | **88,800 (31.92%)** | 18 categories; possible proxy. Missing likely means "not stated". Target rate when missing 6.67% vs 8.35% overall |
| 10 | Employment length | `DAYS_EMPLOYED` | **Calculated** from an entered employment start date | **52,008 (18.69%)** after treating 365243 as missing | See section 6 |
| 11 | Employment-length-missing indicator | from `DAYS_EMPLOYED` | **Calculated** (1 if the value was 365243 or missing, else 0) | 0 | Target rate 5.48% when indicator is 1 vs 9.00% when 0 |
| 12 | Loan-to-income ratio | `AMT_CREDIT` / `AMT_INCOME_TOTAL` | **Calculated** | 0 | |
| 13 | Payment-to-income ratio | `AMT_ANNUITY` / `AMT_INCOME_TOTAL` | **Calculated** | 12 | |
| 14 | Implied loan term (periods) | `AMT_CREDIT` / `AMT_ANNUITY` | **Calculated** | 12 | Period unit not documented; do not call it "months" |

## 5. Sensitive and Proxy Fields (decisions recorded)
| Field | Decision |
|---|---|
| `CODE_GENDER`, `DAYS_BIRTH` (age), `NAME_FAMILY_STATUS`, `CNT_FAM_MEMBERS`, `CNT_CHILDREN` | **Excluded** |
| `NAME_EDUCATION_TYPE`, `OCCUPATION_TYPE`, `NAME_HOUSING_TYPE`, `NAME_INCOME_TYPE` | **Kept, documented as possible proxies** |
| `ORGANIZATION_TYPE`, `NAME_TYPE_SUITE`, `REGION_*` | Not proposed |

**Why proxies matter:** a kept feature can correlate with a protected characteristic (for example "Pensioner" income type with age, or housing with family situation). Excluding a sensitive field does not remove its influence if proxies remain. Bias has **not** been measured. Excluded fields may need to be stored separately from model inputs for a later fairness evaluation (LATER – NOT PART OF INITIAL MVP).

## 6. Data Handling Decisions
- **`DAYS_EMPLOYED` = 365243:** treated as **missing**, plus an indicator feature (#11). In the cash subset this affects 52,008 rows (18.69%): 51,993 Pensioners and 15 Unemployed. The value is a placeholder, not a real duration. How to fill the missing values is a Phase 4 choice.
- **Outliers:** **not removed** (approved in Phase 3 Batch 1). Ratios are calculated from raw values first, then amounts and ratios are capped at the training 99.5th percentile inside the pipeline (`log1p` for Logistic Regression only).
- **Currency:** the dataset does not state a currency, and **it must not be assumed to be INR** (or any other currency). The UI and reports must show amounts without a currency symbol, or with a clearly labelled "dataset units".

## 7. Limitations
1. **Target definition is incomplete:** X days and Y installments are not stated; the prediction horizon is unknown.
2. **Population mismatch:** Home Credit applicants filtered to cash loans. This is not documented as a "personal-loan applicant" population. Country and period are not stated in the files I read. Results must not be claimed for another lender's customers.
3. **No repayment history in this file:** bureau and previous-application data are separate tables, not present. The business problem mentions repayment history, but MVP features contain none.
4. **Possible selection bias:** only applicants who received a loan may appear in the data. *Not verified from the files; confirm from official documentation.*
5. **No application date:** `DAYS_*` values are relative to the application, so a time-based split is not possible from this file alone.
6. **Data quality:** 365243 placeholder, extreme income values, 31.92% missing occupation, rare categories.
7. **Input mismatch:** users will enter a start date; it must be converted to the dataset's "days before application" convention.
8. **Imbalance:** 8.35% positives in the subset.
9. **Proxy bias** (section 5) is not yet measured.
10. **Synthetic demo data**, if used for UI demonstration, must be labelled synthetic.
11. **Cash loans only:** the app must not score revolving loans.

## 8. Licence and Attribution
Data come from a Kaggle competition. **I have not verified the competition's licence and usage rules**; check the official page before any redistribution or publication. Keep the source URL in documentation. `data/raw/` must not be committed to GitHub (`.gitignore` already lists `/data/`).

## 9. Unresolved Decisions
- **U1:** Licence terms.
- **U2:** How to fill missing `DAYS_EMPLOYED` and `OCCUPATION_TYPE` (Phase 4 preprocessing).
- **U3 (resolved):** Outlier policy approved in `DATA_QUALITY_REPORT.md` (raw ratios first, cap at training 99.5th percentile, `log1p` for Logistic Regression only; no rows dropped).
- **U4 (resolved):** `income_type` categories with < 100 training rows (`Student`, `Unemployed`, `Maternity leave`) are grouped into `"Other"` inside the pipeline; `Academic degree` is merged into `Higher education`.
- **U5 (resolved):** users without an employment date tick `no_employment_date` (see `DATABASE_DESIGN.md`); this maps to missing plus the indicator.
- **U6 (resolved):** Missing `AMT_ANNUITY` in training data (6 rows in train) is imputed with the training median inside the pipeline (live entries always include the annuity).
- **U7 (resolved):** Canonical names of the 14 features and all 18 occupation labels are documented in `DATA_DICTIONARY.md`.
