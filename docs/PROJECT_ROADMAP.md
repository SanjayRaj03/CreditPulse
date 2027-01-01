# CreditPulse – Project Roadmap

**Last updated:** 2027-01-02 (Phase 2 complete)
This shows **actual status** only. No durations are given because none have been estimated; effort estimates will be proposed after Phase 3 when the data work is known.
Status key: Done · In progress · Not started.

## 1. Phase Status
| Phase | Status | Deliverables and state |
|---|---|---|
| 1 – Requirements Analysis | **Done** | Six business documents approved (with later amendments) |
| 2 – System Design and Architecture | **Phase 2 complete** | Batches 1–8 approved; the 27 review findings are fixed (`CHANGELOG.md`) |
| 3 – Dataset Collection and EDA | **Started early** | `DATASET_SELECTION.md` approved (read-only inspection of `application_train.csv`, cash loans, 14 features). Data dictionary, EDA notebook, data quality report and preprocessing plan **not started**. Licence unverified |
| 4 – Machine Learning Development | Not started | No training done; **no model or metrics exist** |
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
- The shared feature module (Phase 4) is used by the backend (Phase 5).
- Frontend needs the API contract (`API_DESIGN.md`), not the finished backend.

## 3. Next Steps
1. Phase 2 is complete. Phase 3 has **not** been started and waits for your go-ahead.
2. Start Phase 3 when you decide (plan in `ARCHITECTURE_SUMMARY.md`, section 6).
3. Install test of Python 3.14 with all ML libraries (local machine currently has Python 3.13.5) before Phase 4.

## 4. MVP Scope and LATER Roadmap
**MVP:** customer management, risk prediction, SHAP explanations, one dashboard, Credit Analyst and Admin roles.

**LATER – NOT PART OF INITIAL MVP:** portfolio monitoring and drift; automated retraining; MLflow; PDF and advanced reports; model performance dashboards; additional roles; fraud detection; bureau and enterprise integrations; loan application lifecycle; multi-product lending; notifications; bulk import; fairness evaluation framework across groups; observed-outcome import; token revocation and multi-factor login; database-level audit immutability; read-event audit logging; encryption at rest; secrets manager.

## 5. Document Inventory
| Folder | Files | Status |
|---|---|---|
| `docs/business/` | PROJECT_OVERVIEW, PROBLEM_STATEMENT, BUSINESS_REQUIREMENTS, FUNCTIONAL_REQUIREMENTS, NON_FUNCTIONAL_REQUIREMENTS, USER_ROLES | Approved |
| `docs/architecture/` | SYSTEM_ARCHITECTURE, TECHNOLOGY_STACK, FRONTEND_ARCHITECTURE, SECURITY_AND_DATA_FLOW, ARCHITECTURE_SUMMARY | Approved |
| `docs/data/` | DATASET_SELECTION | Approved. `DATA_DICTIONARY.md` planned for Phase 3 |
| `docs/database/` | DATABASE_DESIGN | Approved |
| `docs/ml/` | ML_ARCHITECTURE | Approved. Model card planned for Phase 4 |
| `docs/api/` | API_DESIGN | Approved |
| `docs/` | `CHANGELOG.md` (review history), this roadmap | Current |
| Not planned | `PROJECT_RISKS.md` and `API_MODULES.md` (decided not to create; risks are in `ARCHITECTURE_SUMMARY.md`, section 4, and modules are covered by `API_DESIGN.md`) | – |
