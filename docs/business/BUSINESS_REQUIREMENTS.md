# CreditPulse – Business Requirements

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)
Priority key: **MVP** = initial release. **LATER** = LATER – NOT PART OF INITIAL MVP.

## 1. Business Objectives
| ID | Objective | Scope |
|---|---|---|
| BO-1 | Estimate probability of payment difficulties (the dataset-defined default-risk target) for an individual borrower | MVP |
| BO-2 | Classify borrowers into configurable risk categories | MVP |
| BO-3 | Explain each prediction through feature contributions | MVP |
| BO-4 | Centralize borrower records and prediction history | MVP |
| BO-5 | Provide one dashboard of the recorded portfolio | MVP |
| BO-6 | Restrict access and record system activity | MVP |
| BO-7 | Track portfolio trends and model drift over time | LATER |
| BO-8 | Produce formal analytical / PDF reports | LATER |
| BO-9 | Support additional loan products and roles | LATER |

## 2. Business Requirements
| ID | Requirement | Objective | Scope |
|---|---|---|---|
| BR-1 | The system shall produce a probability of payment difficulties (a score, not only a yes/no) per borrower | BO-1 | MVP |
| BR-2 | Risk category cut-offs shall be configurable and chosen using validation data and business considerations, not fixed universal values | BO-2 | MVP |
| BR-3 | Every prediction shall show its main contributing features and direction | BO-3 | MVP |
| BR-4 | Explanations shall state they reflect model contribution, not causation | BO-3 | MVP |
| BR-5 | Borrower and prediction records shall be stored and searchable | BO-4 | MVP |
| BR-6 | Each stored prediction shall keep an immutable snapshot of the inputs used, the model version and a timestamp, so it stays reproducible and auditable even if the borrower's data changes later | BO-4 | MVP |
| BR-7 | Dashboard shall show only values computed from stored data and shall keep two kinds of information strictly separate: (a) **Observed outcomes** (actual `TARGET` values) from labelled historical data and (b) **Model-predicted probabilities of payment difficulties and risk categories**. A prediction shall never be presented as an observed outcome or actual default | BO-5 | MVP |
| BR-8 | Access shall be role-based (Credit Analyst, Admin) | BO-6 | MVP |
| BR-9 | User and system actions shall be reviewable by Admin | BO-6 | MVP |
| BR-10 | The system shall not make or imply an automatic loan decision | All | MVP |
| BR-11 | Model evaluation shall use several metrics (for example ROC-AUC, PR-AUC, precision, recall), not accuracy alone | BO-1 | MVP |
| BR-12 | Dataset attribution and license terms shall be preserved | All | MVP |
| BR-13 | Fairness documentation: identify sensitive attributes in the chosen dataset, document dataset limitations and document potential sources of bias (in the model card / dataset docs). No group-level performance claims | BO-1 | MVP |
| BR-14 | Extensive fairness evaluation framework, including model performance assessment across groups where lawful and appropriate | BO-1 | LATER – NOT PART OF INITIAL MVP |

## 3. Business Workflows (MVP)
**W1 – Register borrower:** Analyst enters borrower and financial data → validation → saved → appears in customer list.

**W2 – Assess risk:** Analyst opens borrower → requests prediction → inputs validated → preprocessing pipeline → model → probability and category → stored with input snapshot and model version → shown with SHAP explanation → analyst reviews and decides outside the system.

**W3 – Monitor overview:** Analyst opens dashboard → aggregated counts from stored data, shown in two separately labelled sections: *Observed outcomes* (labelled historical data) and *Model predictions* (predicted probabilities and categories).

**W4 – Administer:** Admin creates or deactivates users, adjusts settings (for example risk thresholds), reviews activity log.

## 4. Constraints
- Individual consumer borrowers only.
- Target definition is inherited from the chosen dataset and must not be reinterpreted.
- No fabricated data; synthetic records must be labelled.
- No regulatory-compliance claims.
- Decision-support only.

## 5. Business Risks (summary; the consolidated risk list is in `ARCHITECTURE_SUMMARY.md`, section 4)
| Risk | Note |
|---|---|
| Dataset population differs from personal-loan customers | Document mismatch; do not over-claim |
| Users over-trust the score | Show disclaimers; keep human review |
| Bias in data or model | Document limitations; flag sensitive attributes |
| Misreading SHAP as cause | Explicit wording in UI |

## 6. Assumptions and Unresolved
- **A1:** No real lender sponsor; "business" requirements are derived from the project brief.
- **U1:** Acceptable model performance targets are undefined until baseline results exist.
- **U2:** Cost of false positives versus false negatives is not known; threshold is therefore configurable.
- **U3 (resolved):** Borrower data fields are defined in `DATABASE_DESIGN.md` and `API_DESIGN.md` from the approved model features (`DATASET_SELECTION.md`).
- **U4:** Source of labelled historical outcomes for the dashboard's observed-default section is unresolved (see FR-DB-5).
