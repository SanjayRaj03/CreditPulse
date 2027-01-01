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

*Assumption: no public self-registration in MVP; Admin creates accounts (U1).*

## 2. Module A – Customer Management
| ID | Requirement |
|---|---|
| FR-CM-1 | Register an individual borrower with personal and financial fields |
| FR-CM-2 | Edit borrower profile and financial information |
| FR-CM-3 | List borrowers with pagination |
| FR-CM-4 | Search borrowers (for example by name or reference ID) |
| FR-CM-5 | View borrower detail including stored prediction history |
| FR-CM-6 | Validate all inputs (types, ranges, required fields) and reject invalid data with clear messages |
| FR-CM-7 | Collect only data needed for prediction and identification (data minimization) |

## 3. Module B – Credit Risk Prediction
| ID | Requirement |
|---|---|
| FR-CR-1 | Analyst requests a prediction for an existing borrower |
| FR-CR-2 | Inputs are validated against the model's expected schema |
| FR-CR-3 | Features are transformed with the saved, versioned preprocessing pipeline (fitted on training data only) |
| FR-CR-4 | System returns a probability of default between 0 and 1 |
| FR-CR-5 | System maps probability to a risk category using configurable thresholds |
| FR-CR-6 | Prediction, category, timestamp, model version and requesting user are stored |
| FR-CR-7 | The model is loaded from stored artifacts; it is never retrained during a prediction request |
| FR-CR-8 | UI states what the target means (as defined by the dataset) and that the output is decision support |

## 4. Module C – SHAP Explainability
| ID | Requirement |
|---|---|
| FR-XAI-1 | Each prediction has a stored or reproducible SHAP explanation |
| FR-XAI-2 | Display top contributing features with value, contribution size and direction (raises or lowers risk) |
| FR-XAI-3 | Visualize contributions (for example a bar chart) |
| FR-XAI-4 | Use plain-language text for feature names and effects |
| FR-XAI-5 | Show a notice: contributions describe model behaviour, not causation |

## 5. Module D – Main Dashboard
| ID | Requirement |
|---|---|
| FR-DB-1 | Show total customer count |
| FR-DB-2 | Show total prediction count |
| FR-DB-3 | Show risk category distribution |
| FR-DB-4 | Show high-risk borrower count |
| FR-DB-5 | Show historical default statistics **only where labelled outcome data exists** in stored records |
| FR-DB-6 | Show risk analytics charts from stored data |
| FR-DB-7 | Empty, loading and error states; no placeholder numbers |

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
- **U1:** Self-registration versus Admin-created accounts (assumed Admin-created).
- **U2:** Whether SHAP values are stored per prediction or recomputed on demand (decide in architecture).
- **U3:** Exact borrower fields depend on the model's dataset (Batch 2).
- **U4:** Whether a "loan application" is its own entity in MVP or just loan fields on the borrower record (decide in Batch 3).
