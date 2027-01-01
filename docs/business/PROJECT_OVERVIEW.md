# CreditPulse – Project Overview

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)

## 1. Identity
| Item | Value |
|---|---|
| Name | CreditPulse |
| Category | FinTech / Machine Learning / Credit Risk Analytics |
| Type | Full-stack decision-support web platform |
| Borrower scope | **Individual consumers / personal-loan applicants only** (no SME or corporate lending) |

## 2. Purpose
CreditPulse helps credit analysts estimate the **probability of payment difficulties** (the dataset-defined default-risk target) of an individual borrower, see a risk category, and understand which features drove the model's score (SHAP).

It is a **decision-support system**. It never approves or rejects a loan. A human analyst makes every decision.

**Terminology:** "default risk" is business shorthand. The predicted event is the Home Credit `TARGET` ("payment difficulties"; see `DATASET_SELECTION.md`). The interface says "payment difficulties" and never shows a prediction as an actual default.

## 3. Vision and Objectives
1. Estimate the probability of payment difficulties (dataset-defined target) for an individual borrower.
2. Classify borrowers into configurable risk categories.
3. Explain each prediction in understandable terms.
4. Centralize borrower records and prediction history.
5. Give one dashboard view of the recorded portfolio.

## 4. MVP Scope (four modules only)
| Module | Summary |
|---|---|
| A. Customer Management | Register, edit, list, search, view individual borrowers and their financial information |
| B. Credit Risk Prediction | Validate input, apply the trained preprocessing pipeline, return a calibrated probability and risk category, store history |
| C. SHAP Explainability | Per-prediction feature contributions (positive and negative) with cautious wording |
| D. Main Dashboard | One dashboard: customer count, prediction count, predicted risk distribution, predicted high-risk count, and observed outcomes (when labelled data exists) shown separately from predictions |

**MVP roles:** Credit Analyst, Admin (see `USER_ROLES.md`).

## 5. Out of Scope for MVP
Everything else is **LATER – NOT PART OF INITIAL MVP**. It may be documented for architectural planning but not built. Examples: advanced portfolio monitoring, automated retraining, fraud detection, enterprise/bureau integrations, advanced or PDF reporting, multi-product lending, regulatory reporting, workflow automation, extra roles, notifications. The full list is in `FUNCTIONAL_REQUIREMENTS.md`.

## 6. Guiding Principles
- **Honest data:** only metrics computed from real database or model data are shown. Any demo data is explicitly labelled synthetic.
- **Target fidelity:** the model's target keeps the exact definition of the dataset provider (Home Credit `TARGET`, see `DATASET_SELECTION.md`). We do not relabel it as "12-month personal-loan default".
- **Human in the loop:** predictions inform, analysts decide.
- **Explanations are not causes:** SHAP shows model contribution, not proof of why someone defaults.
- **No compliance claims** until relevant requirements are implemented and validated.
- **Extensible but simple:** clean module boundaries, no speculative complexity.

## 7. Stakeholders
| Stakeholder | Interest |
|---|---|
| Credit Analyst | Primary user; needs scores and explanations |
| Admin | Manages users, settings and reviews activity |
| Lending / Risk leadership (indirect) | Consistent, explainable risk assessment |
| Borrowers (indirect) | Affected by decisions; fairness and data privacy |
| Compliance / Audit (indirect) | Traceability of predictions and user actions |
| Project developer (you) | Builds and must be able to explain the system |

## 8. Assumptions and Unresolved Decisions
- **A1:** The MVP has no live lender; records come from public datasets, user entry, or labelled synthetic data.
- **A2 (resolved):** input fields follow the approved model features; see `DATASET_SELECTION.md` and `DATABASE_DESIGN.md`.
- **A3:** Risk thresholds are configurable and set from validation data, not universal values.
- **U1 (resolved):** Home Credit `application_train.csv`, cash loans only (`DATASET_SELECTION.md`).
- **U2 (documented):** the dataset population may differ from the personal-loan use case; see `DATASET_SELECTION.md`, section 7.
