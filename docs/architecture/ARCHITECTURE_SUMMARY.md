# CreditPulse – Architecture Summary

**Status:** Approved (Phase 2, Batch 8; 2027-01-02). Summarizes the approved design; it adds no new decisions.
**Reading note:** all 27 findings of the Batch 8 review were fixed on 2027-01-02 (see `CHANGELOG.md`); this summary reflects the corrected documents.
**No results exist yet:** no model has been trained and no performance numbers are claimed. Not a compliance claim.

## 1. System Overview
CreditPulse is a decision-support web application for **individual borrowers (cash loans)**. A **Credit Analyst** registers a borrower, requests a prediction, and reads a risk category and SHAP explanation. An **Admin** also manages users, risk thresholds and the audit log. The model predicts the Home Credit `TARGET` ("payment difficulties"; X days and Y installments are not documented). It never approves or rejects a loan.

**MVP = four modules:** Customer Management, Risk Prediction, SHAP Explainability, one Dashboard (plus login and role checks). Everything else is **LATER – NOT PART OF INITIAL MVP**.

```mermaid
flowchart TB
    B["Browser: React SPA (token in sessionStorage)"]
    C["Caddy (deployment): HTTPS, headers, CSP, serves frontend"]
    subgraph API["FastAPI modular monolith"]
        R["Routers: token, user reload, role, schema"]
        S["Services: customers, risk assessment, dashboard, users, settings, audit"]
        RP["Repositories (SQLAlchemy)"]
        ML["ML layer (library): shared feature code, preprocessing, model, calibrator, SHAP"]
    end
    DB[("PostgreSQL")]
    ART[/"Model artifacts: Joblib + metadata + SHA-256 (read-only for API)"/]
    TR["Offline training pipeline (separate)"]
    B -->|"HTTPS, JSON, Bearer token"| C -->|"internal network"| R --> S --> RP --> DB
    S --> ML
    ART -->|"loaded at startup after hash check"| ML
    TR -->|"writes versions"| ART
    TR -.->|"registers model version"| DB
```

## 2. Key Decisions and Reasons
| Area | Decision | Reason |
|---|---|---|
| Scope | Two roles, four modules, MVP-first | Small, testable, explainable first release |
| Borrowers | Individuals; cash loans only | Closest match to personal loans; revolving loans behave differently (5.48% vs 8.35% positives) |
| Target | Home Credit `TARGET`, wording unchanged | Never reinterpret the provider's definition |
| Architecture | Modular monolith, in-process ML, offline training | Simple; no network hop; never trains on request |
| Stack | React + TypeScript + Vite + Tailwind + Recharts; FastAPI + SQLAlchemy + Pydantic; PostgreSQL; scikit-learn, XGBoost (only if better), SHAP, Joblib; Docker Compose; Caddy for deployment; Python 3.14 target after an install test | One language for API and ML; mature libraries. MLflow is LATER |
| Features | 14 features: 9 entered, 5 calculated. Excluded: `EXT_SOURCE_1-3`, gender, age, family status, family size, children | Data minimization; fairness risk. Education, occupation, housing and income type kept as **possible proxies** |
| Missing data | 365243 becomes missing plus an indicator; occupation missing is its own category; a "no employment date" flag replaces a blank date | Missing is meaningful, not an error |
| Database | 8 tables; borrowers deactivated, never deleted; loan fields inside the financial profile | Audit and simplicity |
| Model release | One operator script (not an API endpoint) checks the artifact hash, registers and activates the model, sets thresholds and writes an audit entry; pre-Phase 4 thresholds are labelled placeholders and only allowed with a `dev-` test model | Controlled, auditable model changes; no unvalidated thresholds with a real model |
| Predictions | Immutable row with input snapshot, thresholds used, model version; SHAP stored per original feature | Reproducible even after profile edits |
| ML process | Stratified 70/15/15, seed 42; tune by cross-validation inside train; calibrate on validation; test used once | No leakage, honest final estimate |
| Probabilities | Calibrated; no resampling by default | Displayed probability must be meaningful |
| SHAP | Explains the model's raw output in that model's own unit, **not** the calibrated probability; UI shows direction and relative size only | Additivity holds; avoids "percentage point" claims |
| Security | Argon2 (library defaults), min 12 characters; JWT HS256, 30 minutes, no refresh; user reloaded each request; 5 failures per email and 20 per IP in 15 minutes then 429; 403 denials logged | Simple, revocable-by-deactivation, brute-force resistant |
| Frontend | `sessionStorage` token, no raw HTML, CSP at deployment; React Context and a small fetch hook, no TanStack Query; desktop and tablet | Simplest approach; XSS risk documented |
| Dashboard | "Model predictions" and "Observed outcomes" always separate; risk figures use latest prediction of **active** customers | Never present a prediction as an actual outcome |

## 3. One Prediction, End to End
1. The analyst opens a borrower page (`/customers/:id`) and clicks **Assess risk**. The button is disabled while saving.
2. The browser sends `POST /api/v1/customers/{id}/predictions` with **no body** and the Bearer token, through Caddy (HTTPS) to the API.
3. The router verifies the token, reloads the user from the database (active, role) and checks the role. 401 or 403 (logged) otherwise.
4. The risk service reads the borrower and financial profile in **one consistent read**; 404 or 409 if missing or inactive. It loads the active model version and current thresholds; 503 if none.
5. It sets the assessment date (**UTC date**) and calls the **shared feature module** (same code as training) to calculate employment length, the missing indicator and three ratios.
6. The ML layer preprocesses, scores, **calibrates** to a probability, and computes SHAP per original feature (raw-output unit).
7. The service maps the probability to Low, Medium or High using the thresholds read in step 4.
8. In **one transaction** it writes the prediction (probability, category, thresholds used, model version, input snapshot), the SHAP rows and an audit entry. Any earlier failure rolls back; nothing partial is stored.
9. The API returns 201. The browser opens `/predictions/:id`, which loads the stored prediction and explanation.
10. The page shows the probability ("payment difficulties, Home Credit definition"), a category badge, the stored inputs as at that time, a SHAP bar chart (direction and relative length, no numbers), and the decision-support and not-causation notices. The analyst decides outside the system.

## 4. Main Risks
| Risk | Type | Mitigation |
|---|---|---|
| Dataset population differs from real personal-loan applicants; target definition incomplete | Business | Document; never claim results for another lender; wording fixed to `TARGET` |
| Users over-trust scores or read SHAP as cause | Business | Notices, relative-only bars, human decision |
| Proxy bias (education, housing, occupation, income type) | Business / ethics | Documented; fairness evaluation is LATER |
| Licence terms unverified | Business | Check the Kaggle page in Phase 3 |
| Model performance unknown; may be weak | Technical | Report honestly; baseline comparison; no promised numbers |
| Train/serve mismatch (employment days, ratios) | Technical | Shared feature module and parity test |
| Library versions (Python 3.14 install test; Joblib files tied to versions) | Technical | Install test first; pin versions |
| Unsafe model file, XSS token theft, brute force, secrets and logs | Security | See `SECURITY_AND_DATA_FLOW.md` threat table |
| Real personal data loaded by mistake | Privacy | Rule: fictional or public data only until retention and erasure exist |
| Observed-outcome source undefined (dashboard panel stays empty) | Scope | Shown as "No observed outcome data"; decide later |

## 5. Open Items by Phase
| Phase | Open items |
|---|---|
| 3 – Data and EDA | Licence; outlier policy; the 18 occupation labels; canonical names for the 14 features; source of observed outcomes (U5); treatment of annuity's 12 missing rows |
| 4 – ML | Fill method for employment length; rare-category threshold and merging; folds; calibration method; threshold values and cost ratio; which models win; XGBoost kept or not; SHAP unit per model; Python 3.14 install test |
| 5 – Backend | Argon2 library; password maximum length; prediction idempotency; failed-prediction audit; retention of `attempted_email` and IP; implementation of the model release script |
| 6 – Frontend | Session-expiry warning (LATER); final feature display names |
| 7 – Testing | Per-endpoint role tests; parity and additivity tests; security checks |
| 8 – Deployment | Caddy certificate method and version; exact CSP; backup location; API docs off; read-only artifact mount |

## 6. Phase 3 Plan – Dataset Collection and EDA
**Goal:** understand and document the data; no model training.
1. **Licence and source:** read the Kaggle competition rules; record attribution and limits.
2. **Data dictionary:** create `docs/data/DATA_DICTIONARY.md` from the real files: verified columns, types, definitions, missing values, the target; the 14 features with three names each (dataset column, API/database field, model feature) and the 18 occupation labels.
3. **Profiling and EDA (read-only on `data/raw/`):** cash-loan subset, class balance, distributions, categories, `DAYS_EMPLOYED` behaviour, income and credit outliers, correlations among income, credit, annuity and the ratios.
4. **Data quality report:** duplicates, invalid values, missing-value patterns, rare categories.
5. **Outlier policy and preprocessing plan:** decide treatments, to be fitted on training data only in Phase 4.
6. **Bias and proxy notes:** outcome rates by the proxy fields (descriptive only); limitations list.
7. **Deliverables:** data dictionary, EDA notebook, data quality report, preprocessing plan, updated dataset documentation.
**Exit criteria:** all open Phase 3 items above decided or explicitly deferred; you approve the documents.
**Not in Phase 3:** splitting for modelling, model fitting, thresholds.
