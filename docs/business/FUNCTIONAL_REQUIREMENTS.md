# CreditPulse – Functional Requirements

**Status:** Phase 1 / Batch 1 – Draft for review
Roles: **CA** = Credit Analyst, **AD** = Admin. All items below are **MVP** unless listed in section 6.

## 1. Module 0 – Access Control (supports all modules)
| ID | Requirement | Role |
|---|---|---|
| FR-AUTH-1 | Users log in with credentials; passwords stored only as secure hashes | CA, AD |
| FR-AUTH-2 | Authentication via JWT; all non-login endpoints protected | CA, AD |
| FR-AUTH-3 | Authorization enforced on the server per role | CA, AD |
| FR-AUTH-4 | Admin creates, edits, deactivates users and assigns a role | AD |
| FR-AUTH-5 | Admin can review an activity (audit) log | AD |
| FR-AUTH-6 | Admin manages system settings (for example risk thresholds) | AD |

*Decision: user accounts are created **by an Admin only**. There is no self-registration. The first Admin is created by a one-time command-line script (see `API_DESIGN.md`).*

## 2. Module A – Customer Management
| ID | Requirement |
|---|---|
| FR-CM-1 | Register an individual borrower. **Fields are unresolved** and will be defined only after Batch 2 (see FR-CM-8) |
| FR-CM-2 | Edit borrower profile and financial information |
| FR-CM-3 | List borrowers with pagination |
| FR-CM-4 | Search borrowers by identifying fields (**which fields: unresolved**) |
| FR-CM-5 | View borrower detail including stored prediction history |
| FR-CM-6 | Validate all inputs (types, ranges, required fields) and reject invalid data with clear messages |
| FR-CM-7 | Collect only data needed for prediction and identification (data minimization) |
| FR-CM-8 | **The Phase 3 (Dataset Collection & EDA) feature mapping must map every feature of the selected model to how CreditPulse obtains it:** (a) entered by a user, (b) calculated by the system from other fields, or (c) not available. Borrower fields are defined only from this mapping; none are assumed beforehand. Features in category (c) must be resolved (excluded, or handled by a documented method) before the model is used |

## 3. Module B – Credit Risk Prediction
| ID | Requirement |
|---|---|
| FR-CR-1 | Analyst requests a prediction for an existing borrower |
| FR-CR-2 | Inputs are validated against the model's expected schema |
| FR-CR-3 | Features are transformed with the saved, versioned preprocessing pipeline (fitted on training data only) |
| FR-CR-4 | System returns a probability of default between 0 and 1 |
| FR-CR-5 | System maps probability to a risk category using configurable thresholds |
| FR-CR-6 | Each prediction is stored with: the probability, category, timestamp, requesting user, model version and an **immutable snapshot of the input values used**. Later changes to the borrower record never modify stored predictions |
| FR-CR-7 | The model is loaded from stored artifacts; it is never retrained during a prediction request |
| FR-CR-8 | UI states what the target means (as defined by the dataset) and that the output is decision support |

## 4. Module C – SHAP Explainability
| ID | Requirement |
|---|---|
| FR-XAI-1 | Each prediction has a stored SHAP explanation, or one that can be reproduced from its stored input snapshot and model version |
| FR-XAI-2 | Display top contributing features with value, contribution size and direction (raises or lowers risk) |
| FR-XAI-3 | Visualize contributions (for example a bar chart) |
| FR-XAI-4 | Use plain-language text for feature names and effects |
| FR-XAI-5 | Show a notice: contributions describe model behaviour, not causation |

## 5. Module D – Main Dashboard
| ID | Requirement |
|---|---|
| FR-DB-1 | Show total customer count |
| FR-DB-2 | Show total prediction count |
| FR-DB-3 | Section **"Model Predictions"**: predicted risk category distribution |
| FR-DB-4 | Section **"Model Predictions"**: count of borrowers *predicted* high-risk (labelled "Predicted high risk") |
| FR-DB-5 | Section **"Observed Outcomes"**: actual default statistics, shown **only where labelled historical outcome data exists** in stored records; otherwise an explicit "No observed outcome data" state |
| FR-DB-6 | Risk analytics charts from stored data, each titled as either *Observed* or *Predicted*. Predicted and observed values are never mixed in one figure or metric |
| FR-DB-7 | Empty, loading and error states; no placeholder numbers |
| FR-DB-8 | A prediction is never labelled or counted as an actual default. Wording such as "predicted probability of default" is used for model output |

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
- **U2:** Whether SHAP values are stored per prediction or recomputed on demand (decide in architecture).
- **U3:** Borrower fields are unresolved; defined only by the Batch 2 feature mapping (FR-CM-8).
- **U5:** Source and storage of labelled observed outcomes (for FR-DB-5) is unresolved.
- **U4:** Whether a "loan application" is its own entity in MVP or just loan fields on the borrower record (decide in Batch 3).
