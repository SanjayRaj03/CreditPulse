# CreditPulse – Problem Statement

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)

## 1. Context
Lenders receive many applications from individual consumers. Each applicant has different income, employment, existing debts, repayment history, credit use and requested loan amount. The lender must estimate how likely a borrower is to fail to repay.

## 2. The Problem
Manual review and fixed rules are slow, can be inconsistent between reviewers, and may miss non-linear patterns across many variables. Even when a statistical score exists, analysts often cannot see *why* a borrower scored high, which reduces trust and makes review harder to justify.

## 3. Challenges
| # | Challenge | Effect |
|---|---|---|
| 1 | Hard to spot high-risk borrowers early | Higher losses, or good borrowers declined |
| 2 | Inconsistent assessments between analysts | Unfair and unpredictable outcomes |
| 3 | Manual, time-consuming evaluation | Slow turnaround |
| 4 | Scattered borrower and prediction records | No history or audit trail |
| 5 | Black-box scores without explanation | Low trust, hard to challenge |
| 6 | No single overview of risk across recorded borrowers | Weak situational awareness |

## 4. Problem Statement
> Individual-loan analysts need a consistent, explainable and auditable way to estimate a borrower's probability of default (payment difficulties, as defined by the dataset's target), see the factors behind that estimate, and view the risk profile of all recorded borrowers in one place, while keeping the final lending decision with a human.

## 5. How CreditPulse Responds (MVP)
| Challenge | MVP response |
|---|---|
| 1, 2, 3 | ML model returns a calibrated probability and a risk category in one request using a fixed, versioned pipeline |
| 4 | Customer records plus stored prediction history (Module A, B) |
| 5 | SHAP per-prediction explanations (Module C) |
| 6 | One main dashboard from real stored data (Module D) |

## 6. Success Criteria (MVP)
- An analyst can register a borrower, request a prediction, and view the probability, category and SHAP explanation.
- Every dashboard number traces to stored records.
- Model performance is reported from a held-out test set using several metrics (not accuracy alone), **in the model card and documentation, not in the MVP interface** (model performance dashboards are LATER). *Target values are unresolved; we will not promise numbers before training.*

## 7. Boundaries
- **Individual borrowers only.** No SME or corporate credit.
- **Not an automated decision engine.** No approve/reject output.
- **No claim of real-time monitoring.** Predictions are point-in-time scores.
- **No causal claims.** Explanations describe model behaviour.
- **Dataset-defined target.** The predicted event is whatever the source dataset's target actually means; the UI and docs must state it exactly (see `DATASET_SELECTION.md`).

## 8. Assumptions and Open Questions
- **A1:** Public datasets act as a proxy for real lending data; performance on them does not guarantee performance at a real lender.
- **A2:** Problems 1 to 6 above are typical of consumer lending but are general industry observations, not measured from a specific institution.
- **Q1:** Should "high-risk" trigger any workflow (for example, flag for senior review) in the MVP, or only display? *Assumed: display only.*
