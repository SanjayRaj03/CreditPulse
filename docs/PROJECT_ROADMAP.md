# CreditPulse – Project Roadmap

**Last updated:** 2027-01-02 (Phase 4 complete)
This shows **actual status** only. No durations are given because none have been estimated; effort estimates will be proposed after Phase 3 when the data work is known.
Status key: Done · In progress · Not started.

## 1. Phase Status
| Phase | Status | Deliverables and state |
|---|---|---|
| 1 – Requirements Analysis | **Done** | Six business documents approved (with later amendments) |
| 2 – System Design and Architecture | **Phase 2 complete** | Batches 1–8 approved; the 27 review findings are fixed (`CHANGELOG.md`) |
| 3 – Dataset Collection and EDA | **Done** | Batches 1–2 approved: `DATASET_SELECTION.md`, `DATA_DICTIONARY.md`, `DATA_QUALITY_REPORT.md`, `PREPROCESSING_PLAN.md`, `.venv` + pinned `requirements.txt` (Python 3.13), `ml/data/` loader/split/profiler, `ml/features/` shared feature module, and 22 passing tests. *(Kaggle licence check and U5 observed-outcome source remain open)* |
| 4 – Machine Learning Development | **Done** | Batches 1–3 approved: `ml/preprocessing/`, `ml/training/`, `ml/evaluation/`, `ml/explainability/`, `ml/inference/`; `HistGradientBoostingClassifier` + Sigmoid calibration (`v1.0.0`, thresholds `0.08 / 0.15`, test ROC-AUC `0.6946`, PR-AUC `0.1755`, Brier `0.073292`); `BASELINE_EVALUATION.md`, `MODEL_COMPARISON.md`, `CALIBRATION_AND_THRESHOLDS.md`, `MODEL_CARD.md`; versioned Joblib bundle + SHA-256 in gitignored `ml/artifacts/v1.0.0/`; 41 passing tests (`xgboost` excluded from deployment runtime) |
| 5 – Backend Development | Not started | No code exists |
| 6 – Frontend Development | Not started | No code exists |
| 7 – Integration, Testing and QA | Not started | – |
| 8 – Deployment, Documentation and Presentation | Not started | Caddy and Docker Compose planned |

### Phase 2 batches
| Batch | Document | Status |
|---|---|---|
| 1 System architecture | `SYSTEM_ARCHITECTURE.md` | Approved |
| 2 Technology stack | `TECHNOLOGY_STACK.md` | Approved |
| 3 Database | `DATABASE_DESIGN.md` | Approved |
| 4 ML architecture | `ML_ARCHITECTURE.md` | Approved |
| 5 API | `API_DESIGN.md` | Approved |
| 6 Frontend | `FRONTEND_ARCHITECTURE.md` | Approved |
| 7 Security and data flow | `SECURITY_AND_DATA_FLOW.md` | Approved |
| 8 Final documentation | `ARCHITECTURE_SUMMARY.md`, this roadmap | Approved |

## 2. Dependencies
```mermaid
flowchart LR
    P1["1 Requirements"] --> P2["2 Architecture"]
    P2 --> P3["3 Data and EDA"]
    P3 --> P4["4 ML"]
    P2 --> P5["5 Backend"]
    P4 --> P5
    P2 --> P6["6 Frontend"]
    P5 --> P6
    P5 --> P7["7 Integration and testing"]
    P6 --> P7
    P7 --> P8["8 Deployment and documentation"]
```
- Backend work can start on customers, users and auth without a model; the prediction endpoint needs a saved model from Phase 4.
- The shared feature module (completed in Phase 3) is used by both Phase 4 training and the Phase 5 backend.
- Frontend needs the API contract (`API_DESIGN.md`), not the finished backend.

## 3. Next Steps
1. Phase 4 is complete. Phase 5 has **not** been started and waits for your go-ahead.
2. Start Phase 5, Batch 1 when you decide: FastAPI project skeleton, configuration, database models/migrations, authentication (Argon2, JWT HS256, rate limiting, first-Admin script), users endpoints, audit base, and `/health`.

## 4. MVP Scope and LATER Roadmap
**MVP:** customer management, risk prediction, SHAP explanations, one dashboard, Credit Analyst and Admin roles.

**LATER – NOT PART OF INITIAL MVP:** portfolio monitoring and drift; automated retraining; MLflow; PDF and advanced reports; model performance dashboards; additional roles; fraud detection; bureau and enterprise integrations; loan application lifecycle; multi-product lending; notifications; bulk import; fairness evaluation framework across groups; observed-outcome import; token revocation and multi-factor login; database-level audit immutability; read-event audit logging; encryption at rest; secrets manager.

## 5. Document Inventory
| Folder | Files | Status |
|---|---|---|
| `docs/business/` | PROJECT_OVERVIEW, PROBLEM_STATEMENT, BUSINESS_REQUIREMENTS, FUNCTIONAL_REQUIREMENTS, NON_FUNCTIONAL_REQUIREMENTS, USER_ROLES | Approved |
| `docs/architecture/` | SYSTEM_ARCHITECTURE, TECHNOLOGY_STACK, FRONTEND_ARCHITECTURE, SECURITY_AND_DATA_FLOW, ARCHITECTURE_SUMMARY | Approved |
| `docs/data/` | DATASET_SELECTION, DATA_DICTIONARY, DATA_QUALITY_REPORT | Approved |
| `docs/database/` | DATABASE_DESIGN | Approved |
| `docs/ml/` | ML_ARCHITECTURE, PREPROCESSING_PLAN, BASELINE_EVALUATION, MODEL_COMPARISON, CALIBRATION_AND_THRESHOLDS, MODEL_CARD | Approved |
| `docs/api/` | API_DESIGN | Approved |
| `docs/` | `CHANGELOG.md` (review history), this roadmap | Current |
| Not planned | `PROJECT_RISKS.md` and `API_MODULES.md` (decided not to create; risks are in `ARCHITECTURE_SUMMARY.md`, section 4, and modules are covered by `API_DESIGN.md`) | – |

## 6. Batch Plan for Phases 3–8
**Status:** Phase 3 (3.1, 3.2) and Phase 4 (4.1, 4.2, 4.3) are **Done**. Phases 5–8 have **not started**. Scope comes from the existing documents only; no new features. 16 batches in total.
**Working rule for every batch** (same as Phase 2): deliver one batch, summarize (what was done, files, decisions, open items), ask three interview questions, then **stop for your approval**. Tests are written with the code in each batch. No effort estimates are given yet.

| Phase | Batches | Count |
|---|---|:-:|
| 3 – Dataset and EDA | 3.1, 3.2 (**Done**) | 2 |
| 4 – Machine learning | 4.1, 4.2, 4.3 (**Done**) | 3 |
| 5 – Backend | 5.1, 5.2, 5.3, 5.4 | 4 |
| 6 – Frontend | 6.1, 6.2, 6.3 | 3 |
| 7 – Integration and testing | 7.1, 7.2 | 2 |
| 8 – Deployment and documentation | 8.1, 8.2 | 2 |

### Phase 3 – Dataset Collection and EDA
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **3.1 Licence and data dictionary** | Verify the Kaggle licence and attribution; profile `application_train.csv` (read-only); document verified columns, types, definitions, missing values and the `TARGET`; canonical names for the 14 features (dataset column, API/database field, model feature); the 18 occupation labels | `DATA_DICTIONARY.md`; licence note in `DATASET_SELECTION.md` | `DATASET_SELECTION.md` |
| **3.2 EDA, quality and preprocessing plan** | Cash-loan subset EDA: distributions, `DAYS_EMPLOYED` behaviour, income/credit outliers, correlations among income, credit, annuity and ratios; duplicates, invalid values, rare categories; descriptive outcome rates by proxy fields; decide outlier policy and rare-category handling; decide observed-outcome source (U5) or defer it explicitly | EDA notebook, data quality report, preprocessing plan, updated limitations and bias notes | 3.1, `ML_ARCHITECTURE.md` section 3 |

### Phase 4 – Machine Learning Development
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **4.1 Environment and feature pipeline** | Python 3.13 install check for XGBoost and SHAP; stratified 70/15/15 split, seed 42; shared feature module (employment length, indicator, three ratios); preprocessing fitted on training data only; leakage and parity tests | Environment record, feature module, preprocessing pipeline, split record, tests | 3.2, `ML_ARCHITECTURE.md` sections 2, 3, 10 |
| **4.2 Model training and comparison** | Logistic Regression baseline vs Decision Tree, Random Forest, gradient boosting (XGBoost only if clearly better); cross-validation tuning inside the training set; class-imbalance comparison; metrics (ROC-AUC, PR-AUC, precision, recall, F1, confusion matrix, Brier); calibration methods compared by cross-validation within the validation set | Experiment result files, model comparison report (real numbers only) | 4.1, `ML_ARCHITECTURE.md` sections 4–6 |
| **4.3 Thresholds, SHAP, artifacts and model card** | Final calibration; threshold table and recommended starting thresholds; SHAP per original feature with the per-model additivity test and `shap_unit`; one test-set evaluation; Joblib artifact, metadata file and SHA-256 hash; model card (target, population, limitations, proxy fields, no fairness claims) | Versioned artifact folder, evaluation report, explainability outputs, model card | 4.2, `ML_ARCHITECTURE.md` sections 7–9 |

### Phase 5 – Backend Development
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **5.1 Foundation, authentication and users** | Project skeleton and layers; configuration from environment; database models and migrations; Argon2, JWT (HS256, 30 minutes), login with limits (5 per email, 20 per IP, 429), change password, logout, first-Admin script; user endpoints with last-Admin guard; audit logging base; error format; `/health` | Runnable API with auth and users, migrations, tests | `API_DESIGN.md`, `DATABASE_DESIGN.md`, `SECURITY_AND_DATA_FLOW.md` |
| **5.2 Customers, settings and audit** | Customer create (one transaction with profile), list with search and pagination, detail, edit, profile replace with the employment rule, deactivate/reactivate (Admin); risk-threshold settings with ordering checks; `/audit-logs`; 403 logging | Customer and settings endpoints, validation matching the database, tests | 5.1 |
| **5.3 ML integration and predictions** | Model loader with hash and version checks, read-only artifact use; model release script (register, activate, seed thresholds or placeholders, audit entry); prediction endpoint (consistent read, shared feature module, calibrate, SHAP, snapshot, one transaction, failure rules); history, detail and explanation endpoints | Working prediction flow, release script, integration tests. Needs the 4.3 artifact; a labelled `dev-` test model may be used earlier | 4.3, 5.2, `API_DESIGN.md` section 5 |
| **5.4 Dashboard and API hardening** | `/dashboard/summary` (predicted vs observed kept separate, active customers only); role-by-endpoint test matrix; API docs off in deployment mode; safe logging review; OpenAPI check against `API_DESIGN.md` | Dashboard endpoint, complete endpoint tests, documented API | 5.3 |

### Phase 6 – Frontend Development
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **6.1 App foundation and authentication UI** | Vite/React/TypeScript/Tailwind project; folder structure; routing and role guards; Axios client with 401/403/429 handling; `sessionStorage` token; login and change-password pages; layout and shared components; amount and time formatting | Running shell with auth and reusable components, component tests | `FRONTEND_ARCHITECTURE.md` sections 1–5 |
| **6.2 Customers and predictions UI** | Customer list with URL-based search and pagination; register/edit forms with the employment start date / "no employment date" rule; customer detail and history; **Assess risk**; prediction page with SHAP chart (direction and relative size only), notices and test-model banner | Customer and prediction pages, tests | 6.1, 5.2, 5.3 |
| **6.3 Dashboard, administration and polish** | Dashboard with separate "Model predictions" and "Observed outcomes" panels; admin users, thresholds (placeholder banner) and audit log pages; loading, empty and error states; accessibility checks; desktop and tablet layouts | Complete interface integrated with the APIs, tests | 6.2, 5.4 |

### Phase 7 – Integration, Testing and QA
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **7.1 Integration and functional testing** | End-to-end flows for both roles; API, database and ML integration tests; parity and additivity tests run against the real artifact; model performance verification (reported metrics reproduce); bug fixing | Integration test report, fixed defects | Phases 4–6 |
| **7.2 Security testing and fixes** | Check each threat in the threat table (XSS, SQL injection, access control, brute force, secrets, unsafe model files, logs); rate-limit behaviour; dependency review; fix findings; final test report | Security test report, fixes, verified integrated application | 7.1, `SECURITY_AND_DATA_FLOW.md` |

### Phase 8 – Deployment, Documentation and Presentation
| Batch | Scope | Deliverables | Based on |
|---|---|---|---|
| **8.1 Containers and deployment** | Docker Compose (database, API, Caddy with built frontend); environment files and `.env.example`; HTTPS approach, CSP and security headers; read-only artifact mount; manual backup and one tested restore; API docs off | Deployable stack, deployment notes, restore test record | `TECHNOLOGY_STACK.md`, `SECURITY_AND_DATA_FLOW.md` |
| **8.2 Documentation and demonstration** | README, architecture diagrams check, API documentation, final model card and limitations, demo script using clearly labelled fictional data, final cross-document consistency review and change log | README, final documentation set, demonstration | All phases |

### Dependencies and notes
- Order is sequential by phase as approved. Batches 5.1 and 5.2 could start before Phase 4 ends, but 5.3 needs the Phase 4 artifact.
- Items that stay **LATER – NOT PART OF INITIAL MVP** (drift monitoring, retraining, MLflow, reports, extra roles, and so on) are not in any batch.
- Open items are assigned as in `ARCHITECTURE_SUMMARY.md`, section 5.
