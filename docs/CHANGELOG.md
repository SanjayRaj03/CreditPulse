# CreditPulse – Documentation Change Log

Records review rounds and the fixes applied to the documents. Design content lives in the other documents; this file is history only.

## 2027-01-02 – Phase 3 Batch 1 decisions recorded
Recorded four approved decisions across `DATA_QUALITY_REPORT.md`, `ML_ARCHITECTURE.md`, `DATASET_SELECTION.md`, `TECHNOLOGY_STACK.md`, `ARCHITECTURE_SUMMARY.md`, and `PROJECT_ROADMAP.md`:
- Outliers: compute ratios from raw values first, then cap amounts and ratios at the training 99.5th percentile; `log1p` for Logistic Regression only; no rows dropped.
- Rare categories (inside pipeline only): `income_type` < 100 training rows → `"Other"`; `Academic degree` merged into `Higher education`.
- Missing `AMT_ANNUITY`: impute with training median.
- Python 3.13 accepted (replacing the Python 3.14 target).

## 2027-01-02 – Phase 2 closed
Batch 8 summary approved; roadmap set to "Phase 2 complete". Three proposals approved: the future-date check on the employment start date, the separate audit entry for failed predictions, and the version policy. Recorded that Credit Analysts see risk thresholds only as stored on each prediction (`USER_ROLES.md`, `FUNCTIONAL_REQUIREMENTS.md`).

## 2027-01-02 – Phase 2 Batch 8 review (27 findings fixed)
| Group | Findings fixed |
|---|---|
| Terminology | "Default" wording replaced by "payment difficulties (Home Credit `TARGET`)" in requirements, overview and problem statement; FR-DB-8 reworded |
| Outdated references | Old "decided in Batch 2/3" statements and unresolved items updated in the business documents, system architecture, technology stack and dataset selection |
| Missing requirements | Added FR-AUTH-7 to FR-AUTH-9, FR-CM-9, NFR-SEC-8 to NFR-SEC-10; clarified FR-XAI-1, FR-XAI-2, FR-DB-2 to FR-DB-5 |
| Consistency | ML layer no longer maps risk categories (services do, with database thresholds); stored SHAP only; active customers only on the dashboard; prediction page uses stored thresholds |
| Database | Added `model_versions.shap_unit`, two-decimal amounts, extra indexes, model release script and placeholder-threshold rule |
| Data | Canonical feature names and occupation labels moved to the Phase 3 data dictionary |
| Housekeeping | Status lines set to Approved; this change log created; PROJECT_RISKS.md and API_MODULES.md will **not** be created (risks are in `ARCHITECTURE_SUMMARY.md`, section 4; modules are covered by `API_DESIGN.md`) |

## 2027-01-02 – Phase 2 Batch 7 review (6 conflicts fixed)
| # | Conflict | Resolution |
|---|---|---|
| 1 | NFR-SEC-1 said "bcrypt or Argon2" | Now Argon2 |
| 2 | `USER_ROLES.md` matrix omitted some permissions | Added change own password, Admin-only borrower deactivation, Analyst read of thresholds |
| 3 | No reverse proxy in the stack | Caddy added for deployment |
| 4 | API documentation pages not addressed | Off in deployment |
| 5 | 403 denials and reads not audited | 403 denials logged; read-event logging is LATER |
| 6 | Artifact folder not stated as read-only for the API | Added to `ML_ARCHITECTURE.md` |
