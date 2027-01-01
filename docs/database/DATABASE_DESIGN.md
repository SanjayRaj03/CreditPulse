# CreditPulse – Database Design (MVP)

**Status:** Approved (Phase 2, Batch 3; amended 2027-01-02). Design only: no code, no migrations.
**Database:** PostgreSQL (approved). **Access:** only through repositories/ORM (approved architecture).
**Inputs:** approved 14 features in `DATASET_SELECTION.md` (cash loans only). Table list is MVP only.

## 1. Design Decisions
| Decision | Choice | Reason | Alternative | Trade-off |
|---|---|---|---|---|
| Roles | A `role` column on `users` (two fixed values) | Only 2 roles in MVP | Separate `roles` table | A table is more flexible for LATER roles, but adds a join now; adding a role later needs a small change |
| Loan application | **No separate entity.** Loan fields sit in the borrower's financial profile (**approved**) | Simpler; each prediction keeps its own input snapshot, so history is not lost | `loan_applications` table | Cannot track several loans per borrower as separate records (LATER) |
| Prediction inputs | **Snapshot stored as JSON** on the prediction | Model features change between versions | One column per feature | JSON is flexible but has weaker database constraints; validation is done by the API before saving |
| SHAP values | **One row per feature per prediction** in its own table | Can be checked, joined and aggregated (for example, average impact per feature) | JSON column on `predictions` | More rows (about 14 per prediction), but queryable |
| Deleting | Borrowers are **deactivated**, never deleted; predictions are never updated or deleted | Audit and traceability | Hard delete | Data accumulates; privacy deletion rules are unresolved |
| Currency | Amounts stored as plain numbers; **no currency is assumed** | Dataset gives none | Currency column | Revisit if real currency becomes known |

## 2. ER Diagram
```mermaid
erDiagram
    users ||--o{ customers : "creates"
    users ||--o{ predictions : "requests"
    users ||--o{ audit_logs : "performs"
    users ||--o{ system_settings : "last updates"
    customers ||--|| financial_profiles : "has current"
    customers ||--o{ predictions : "assessed in"
    model_versions ||--o{ predictions : "produced"
    predictions ||--o{ prediction_explanations : "explained by"

    users {
        bigint id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        varchar role
        boolean is_active
        timestamptz last_login_at
        timestamptz created_at
        timestamptz updated_at
    }
    customers {
        bigint id PK
        varchar customer_ref UK
        varchar full_name
        boolean is_active
        bigint created_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    financial_profiles {
        bigint id PK
        bigint customer_id FK, UK
        numeric income_total
        numeric loan_amount
        numeric loan_annuity
        varchar income_type
        varchar education_type
        varchar housing_type
        boolean owns_realty
        boolean owns_car
        varchar occupation_type "nullable"
        boolean no_employment_date
        date employment_start_date "nullable"
        timestamptz updated_at
    }
    model_versions {
        bigint id PK
        varchar version_label UK
        varchar artifact_path
        varchar artifact_sha256
        jsonb feature_list
        text target_definition
        text training_population
        varchar shap_unit
        jsonb metrics "nullable"
        boolean is_active
        timestamptz created_at
    }
    predictions {
        bigint id PK
        bigint customer_id FK
        bigint model_version_id FK
        bigint requested_by FK
        numeric probability
        varchar risk_category
        numeric threshold_medium
        numeric threshold_high
        double shap_base_value
        jsonb input_snapshot
        timestamptz created_at
    }
    prediction_explanations {
        bigint id PK
        bigint prediction_id FK
        varchar feature_name
        double shap_value
        smallint rank_by_impact
    }
    system_settings {
        varchar key PK
        jsonb value
        bigint updated_by FK
        timestamptz updated_at
    }
    audit_logs {
        bigint id PK
        bigint user_id FK "nullable"
        varchar action
        varchar entity_type
        bigint entity_id "nullable"
        jsonb details
        varchar ip_address
        varchar attempted_email "nullable, indexed"
        timestamptz created_at
    }
```
*`customer_ref` and `full_name` are identification fields (not in the dataset). **Only fictional names may be stored.** `employment_start_date` and `no_employment_date` are inputs defined in section 4. Data minimization applies: no age, family, gender or address are stored.*

## 3. Tables and Constraints
| Table | Purpose | Key constraints |
|---|---|---|
| `users` | Login accounts | `email` unique (case-insensitive); `role` in (`credit_analyst`, `admin`); password stored only as an Argon2 hash; inactive users cannot log in |
| `customers` | Borrower identity | `customer_ref` unique, not null; `full_name` not null, **fictional names only**; `created_by` not null, foreign key to `users` (RESTRICT, so a user who created customers cannot be deleted; users are deactivated); never deleted, only `is_active = false` |
| `financial_profiles` | Current inputs entered by the analyst (one per customer) | `customer_id` unique (1:1); `income_total`, `loan_amount`, `loan_annuity` > 0 and not null, stored with **two decimal places** (precision set at implementation) (annuity is always required at entry); **check: exactly one of `employment_start_date` (not null) or `no_employment_date = true`, never both and never neither**; see section 4 |
| `model_versions` | Registry of trained models | `version_label` unique; at most **one** row with `is_active = true`; records target definition and training population as text so the meaning of `TARGET` travels with the model; `shap_unit` not null (for example log-odds or probability units; confirmed by the additivity test; the API returns it with every explanation); `metrics` stays empty until real evaluation exists |
| `predictions` | One immutable result per request | `probability` between 0 and 1; `risk_category` in (`low`, `medium`, `high`); **check: 0 < `threshold_medium` < `threshold_high` < 1** (copied thresholds must be ordered); `input_snapshot` not null; foreign keys use RESTRICT (no cascading delete); the application never updates or deletes rows |
| `prediction_explanations` | Stored SHAP values | unique (`prediction_id`, `feature_name`); `shap_value` not null |
| `system_settings` | Admin-configurable settings, for example the two risk thresholds | key is primary key. The threshold setting is validated by the application: `threshold_medium` < `threshold_high`, both between 0 and 1, and a save that breaks this is rejected. The database also re-checks the copy stored on each prediction |
| `audit_logs` | Activity log (append-only) | `user_id` nullable (failed logins); **`attempted_email` nullable**, filled **only** for failed-login events **and failed change-password events** (stored lower-case, length-limited; for change-password it holds the user's own email) and empty for all other events; `details` must not hold passwords or full financial data |

**Transaction and integrity rules (application level for the MVP)**
- **Creating a borrower:** the `customers` row and its `financial_profiles` row are saved in **one transaction**. If either fails, neither is saved, so a customer never exists without a profile.
- **Saving a prediction:** the `predictions` row, all its `prediction_explanations` rows and the audit entry are saved in one transaction.
- **Immutability:** enforced by application rule only for the MVP (decision U7); no database triggers or permission restrictions yet.

**Model release and initial thresholds (one operator script, not an API endpoint).** After a model is trained, a single command-line script does the following in **one transaction**: (1) checks the artifact folder and its SHA-256 hash; (2) creates the `model_versions` row from the metadata file (label, path, hash, feature list, target definition, training population, `shap_unit`, metrics); (3) makes it the only active version; (4) sets the `risk_thresholds` setting from the recommended starting values in the metadata, **unless an Admin has already set real thresholds**, in which case those are kept; (5) writes an audit entry (`model_activated`, version label, hash; no user).
**Placeholders:** before Phase 4 no validated thresholds exist. Any thresholds seeded at that stage are **PLACEHOLDERS** (flag `is_placeholder = true` inside the setting value; not derived from validation data) and are allowed only together with a clearly labelled development test model (`version_label` starting with `dev-`, not trained on real data). The script replaces placeholder thresholds when a real model is released, and refuses to activate a model that is not a `dev-` model while placeholder thresholds would remain. An Admin saving thresholds sets `is_placeholder` to false.

## 4. Approved Feature Handling
| Rule | Design |
|---|---|
| **Employment length may be empty** | The profile stores `employment_start_date` (nullable) and `no_employment_date` (boolean). **Exactly one applies:** either a start date is entered, or the analyst ticks `no_employment_date` (for example pensioners); never both, never neither. This makes a missing date a deliberate answer rather than an accidental blank. The model feature (days before assessment) is calculated at prediction time and put in the snapshot. With `no_employment_date = true`, the snapshot holds empty employment length and indicator = 1. The dataset placeholder 365243 is never stored |
| **Occupation may be empty** | `occupation_type` is **nullable**. Empty means "not stated", not an error |
| **Income type keeps the original value** | `income_type` stores the dataset's original label (Working, Commercial associate, Pensioner, State servant, Student, Unemployed, Maternity leave). No merging of rare categories in the database; any merging is a preprocessing step (open item U4) |
| Other categories | Education (5), housing (6) and occupation (18) values restricted to the dataset's original labels. The exact occupation list is recorded in the Phase 3 data dictionary, not invented here |
| Calculated features | Loan-to-income, payment-to-income, implied term, employment length and the missing indicator are **not stored on the profile**; they are calculated and stored only in the snapshot |
| Outliers | No range limit beyond > 0; outlier policy stays in Phase 3 (U3) |

## 5. Prediction Snapshot and Stored SHAP
**`input_snapshot` (JSON) holds:** the assessment date; the raw entered values; the calculated values exactly as fed to the model; and the snapshot format version. Later edits to `financial_profiles` never change it.

**What a stored prediction can answer without the current profile:** inputs, model version (via `model_version_id`), thresholds that were in force (copied into the prediction, so later Admin changes do not rewrite history), probability, category and explanation.

**SHAP storage:** one `prediction_explanations` row per **original** approved feature (decision: shown per original feature), plus `shap_base_value` on the prediction. Where the model encodes a category into several columns, the encoded columns' SHAP values are summed back into the one original feature before storing. Base value plus the sum of SHAP values should match the model's output for that prediction (checked in tests, in the model's output scale; probability scale is not assumed).

## 6. Indexes
| Index | Supports |
|---|---|
| `users(lower(email))` unique | Login |
| `customers(customer_ref)` unique; `customers(lower(full_name))` | Search (FR-CM-4) |
| `financial_profiles(customer_id)` unique | 1:1 lookup |
| `predictions(customer_id, created_at DESC)` | Prediction history, latest prediction |
| `predictions(risk_category)`; `predictions(created_at)` | Dashboard counts and charts |
| `predictions(model_version_id)` | Filter by model |
| `prediction_explanations(prediction_id)` (covered by unique key) | Load an explanation |
| `model_versions(is_active)` partial unique | One active model |
| `audit_logs(created_at)`; `(user_id)`; `(entity_type, entity_id)` | Admin activity review |
| `audit_logs(attempted_email, created_at)`; `(ip_address, created_at)` | Failed-login limit: counting recent failures by email and by IP address (see `API_DESIGN.md`) |
| `audit_logs(action, created_at)` | Admin filter by action (`/audit-logs`) |
| `customers(is_active)` | Customer list filter and dashboard counts |

## 7. Dashboard Support
- **Customers and predictions counts, risk distribution, predicted high-risk count:** computed from `customers` and `predictions` (labelled "Predicted").
- **Decision:** risk distribution and predicted high-risk count use each **active** borrower's **latest** prediction; total prediction count uses all stored rows.
- **Observed outcomes (FR-DB-5):** **no table exists** for them because the source of labelled outcomes is still unresolved (U5). Until it is decided, the dashboard shows "No observed outcome data". Adding outcomes later means a new table, not a change to the prediction tables.

## 8. Decisions and Unresolved
**Decided:** loan fields stay in the financial profile (no separate loan application table); `customer_ref` and `full_name` are kept, with fictional names only; SHAP is stored per original feature; the dashboard risk distribution uses the latest prediction per customer; annuity is required at entry; immutability is an application rule for the MVP; allowed-value lists are database checks.

**Unresolved:**
- Source of observed outcomes (stays open; no table yet).
- Retention and privacy rules for identification fields (only fictional data is used for now).
- How missing annuity values in the training data are handled (Phase 4; live entries always include the annuity).
- Whether to add database-level immutability later (LATER).
- Retention period for `attempted_email` and `ip_address` values. A mistyped password could be entered in the email field, so these values are personal data and should be deleted after a set period.
