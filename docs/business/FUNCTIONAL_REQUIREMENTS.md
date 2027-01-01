# CreditPulse – Functional Requirements

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)
Roles: **CA** = Credit Analyst, **AD** = Admin. All items below are **MVP** unless listed in section 6.

## 1. Module 0 – Access Control (supports all modules)
| ID | Requirement | Role |
|---|---|---|
| FR-AUTH-1 | Users log in with credentials; passwords stored only as secure hashes | CA, AD |
| FR-AUTH-2 | Authentication via JWT; all non-login endpoints protected | CA, AD |
| FR-AUTH-3 | Authorization enforced on the server per role | CA, AD |
| FR-AUTH-4 | Admin creates, edits, deactivates users and assigns a role | AD |
| FR-AUTH-5 | Admin can review an activity (audit) log | AD |
| FR-AUTH-6 | Admin manages system settings (for example risk thresholds); Credit Analysts see the thresholds only as stored on each prediction (no separate page) | AD (edit), CA (per prediction) |
| FR-AUTH-7 | Any logged-in user can change their own password (minimum 12 characters) | CA, AD |
| FR-AUTH-8 | Failed logins are limited per email and per IP address (429 when exceeded); wrong current passwords in change-password count towards the email limit; responses do not reveal whether an email exists | All |
| FR-AUTH-9 | Access denials (403) and failed logins are written to the audit log | CA, AD |

*Decision: user accounts are created **by an Admin only**. There is no self-registration. The first Admin is created by a one-time command-line script (see `API_DESIGN.md`).*

## 2. Module A – Customer Management
| ID | Requirement |
|---|---|
| FR-CM-1 | Register an individual borrower with identification fields (`customer_ref`, `full_name`) and the financial profile fields defined in `DATABASE_DESIGN.md` and `API_DESIGN.md` |
| FR-CM-2 | Edit borrower profile and financial information |
| FR-CM-3 | List borrowers with pagination |
| FR-CM-4 | Search borrowers by `customer_ref` or `full_name` (partial, case-insensitive) |
| FR-CM-5 | View borrower detail including stored prediction history |
| FR-CM-6 | Validate all inputs (types, ranges, required fields) and reject invalid data with clear messages |
| FR-CM-7 | Collect only data needed for prediction and identification (data minimization) |
| FR-CM-8 | **The Phase 3 (Dataset Collection & EDA) feature mapping must map every feature of the selected model to how CreditPulse obtains it:** (a) entered by a user, (b) calculated by the system from other fields, or (c) not available. Borrower fields are defined only from this mapping; none are assumed beforehand. Features in category (c) must be resolved (excluded, or handled by a documented method) before the model is used. *Completed for the 14 approved features in `DATASET_SELECTION.md`; canonical feature names are added in the Phase 3 data dictionary.* |
| FR-CM-9 | Only an Admin can deactivate or reactivate a borrower; borrowers are never deleted, and deactivated borrowers cannot be assessed or edited |

## 3. Module B – Credit Risk Prediction
| ID | Requirement |
|---|---|
| FR-CR-1 | Analyst requests a prediction for an existing borrower |
| FR-CR-2 | Inputs are validated against the model's expected schema |
| FR-CR-3 | Features are transformed with the saved, versioned preprocessing pipeline (fitted on training data only) |
| FR-CR-4 | System returns a calibrated probability of payment difficulties (Home Credit `TARGET`) between 0 and 1 |
| FR-CR-5 | System maps probability to a risk category using configurable thresholds |
| FR-CR-6 | Each prediction is stored with: the probability, category, timestamp, requesting user, model version and an **immutable snapshot of the input values used**. Later changes to the borrower record never modify stored predictions |
| FR-CR-7 | The model is loaded from stored artifacts; it is never retrained during a prediction request |
| FR-CR-8 | UI states what the target means (as defined by the dataset) and that the output is decision support |

## 4. Module C – SHAP Explainability
| ID | Requirement |
|---|---|
| FR-XAI-1 | Each prediction has a stored SHAP explanation (one value per original feature, saved with the prediction and never recomputed) |
| FR-XAI-2 | Display top contributing features with the feature value, direction (raises or lowers risk) and relative size (no percentage-point claims) |
| FR-XAI-3 | Visualize contributions (for example a bar chart) |
| FR-XAI-4 | Use plain-language text for feature names and effects |
| FR-XAI-5 | Show a notice: contributions describe model behaviour, not causation |

## 5. Module D – Main Dashboard
| ID | Requirement |
|---|---|
| FR-DB-1 | Show total customer count |
| FR-DB-2 | Show total prediction count (all stored predictions) |
| FR-DB-3 | Section **"Model Predictions"**: predicted risk category distribution (latest prediction of each **active** customer) |
| FR-DB-4 | Section **"Model Predictions"**: count of borrowers *predicted* high-risk (active customers, labelled "Predicted high risk") |
| FR-DB-5 | Section **"Observed Outcomes"**: actual observed `TARGET` outcome statistics, shown **only where labelled historical outcome data exists** in stored records; otherwise an explicit "No observed outcome data" state |
| FR-DB-6 | Risk analytics charts from stored data, each titled as either *Observed* or *Predicted*. Predicted and observed values are never mixed in one figure or metric |
| FR-DB-7 | Empty, loading and error states; no placeholder numbers |
| FR-DB-8 | A prediction is never labelled or counted as an observed outcome or actual default. Model output is worded "predicted probability of payment difficulties" |

## 6. LATER – NOT PART OF INITIAL MVP
| Feature | Category |
|---|---|
| Advanced portfolio monitoring, concentration analysis, trend comparison | Analytics |
| Model drift monitoring; model performance dashboards | Monitoring |
| Automated model retraining | MLOps |
| Fraud detection | Risk |
| Enterprise integrations; live credit bureau integrations | Integration |
| Advanced reporting, PDF reports, scheduled reports | Reporting |
| Multi-product lending support | Product |
| Advanced regulatory reporting | Compliance |
| Workflow automation and approval workflows | Workflow |
| Additional roles (Loan Officer, Risk Manager, Data Scientist) | Security |
| Notifications (email, alerts) | Platform |
| Bulk import of borrowers | Data |
| Loan application lifecycle management | Product |

## 7. Unresolved Decisions
- **U1 (resolved):** accounts are created by an Admin only; no self-registration.
- **U2 (resolved):** SHAP values are stored with each prediction.
- **U3 (resolved):** Borrower fields are defined in `DATABASE_DESIGN.md` and `API_DESIGN.md` from `DATASET_SELECTION.md`.
- **U5:** Source and storage of labelled observed outcomes (for FR-DB-5) is unresolved.
- **U4 (resolved):** no separate loan application entity; loan fields are in the financial profile.
