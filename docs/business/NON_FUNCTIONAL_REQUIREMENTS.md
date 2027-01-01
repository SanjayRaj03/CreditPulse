# CreditPulse – Non-Functional Requirements

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)
Targets marked *(proposed)* are design goals to be validated, not measured results.

## 1. Security
| ID | Requirement |
|---|---|
| NFR-SEC-1 | Passwords hashed with a strong adaptive algorithm (Argon2); never stored or logged in plaintext |
| NFR-SEC-2 | JWT with expiry; secrets loaded from environment variables, never committed |
| NFR-SEC-3 | Server-side role checks on every protected endpoint |
| NFR-SEC-4 | All input validated by schema; database access via an ORM / parameterized queries (SQL injection prevention) |
| NFR-SEC-5 | HTTPS in any non-local deployment |
| NFR-SEC-6 | Errors return safe messages without stack traces or internals |
| NFR-SEC-7 | Login attempts and sensitive actions written to an audit log |
| NFR-SEC-8 | Failed logins limited per email and per IP address (429); responses do not reveal whether an email exists |
| NFR-SEC-9 | Password minimum 12 characters; access token lifetime 30 minutes |
| NFR-SEC-10 | Content Security Policy and security headers at deployment (set by the reverse proxy) |

## 2. Privacy and Data Minimization
- Store only fields needed for identification and prediction.
- **No real personal data in the MVP:** only fictional or labelled synthetic records, plus public datasets for training, until retention and erasure rules exist (see `SECURITY_AND_DATA_FLOW.md`, section 8).
- Sensitive attributes in the chosen dataset are identified and handled deliberately (see section 6).

## 3. Performance *(proposed)*
| ID | Target |
|---|---|
| NFR-PERF-1 | Single prediction, including SHAP, returns in a few seconds on a standard laptop/container |
| NFR-PERF-2 | List and search pages respond in under ~1 second for the MVP data volume |
| NFR-PERF-3 | Database indexes on search and foreign-key columns |

*Unresolved:* exact thresholds are set after measuring a real model.

## 4. Reliability and Data Integrity
- Database constraints (keys, not-null, checks) protect integrity.
- Failed predictions return a clear error and store no partial record.
- Each prediction is traceable to the model version and an immutable snapshot of the inputs used. Later edits to borrower data do not alter stored predictions.

## 5. Reproducibility and ML Quality
| ID | Requirement |
|---|---|
| NFR-ML-1 | Fixed random seeds; documented training data version |
| NFR-ML-2 | Preprocessing fitted on training data only; same pipeline reused at inference (no leakage) |
| NFR-ML-3 | Model and preprocessor artifacts versioned and saved |
| NFR-ML-4 | Evaluation on a held-out test set using multiple metrics; results recorded, never invented |
| NFR-ML-5 | No retraining inside the prediction API |

## 6. Responsible AI
**MVP:**
- Document dataset population, target definition and limitations in a model card.
- Identify and document sensitive attributes in the chosen dataset.
- Document potential sources of bias.
- Do not treat protected characteristics as ordinary decision features without explicit review.
- MVP makes no claims about fairness or equal performance across groups.

**LATER – NOT PART OF INITIAL MVP:** an extensive fairness evaluation framework, including model performance assessment across groups where lawful and appropriate.

**MVP (continued):**
- Explanations avoid causal claims.
- No claim of regulatory compliance.
- Human review of every lending decision.

## 7. Usability and Accessibility
- Clean, consistent, responsive interface.
- Meaningful loading, empty and error states.
- Keyboard navigable, sufficient color contrast; risk shown with text labels, not color alone.

## 8. Maintainability and Testing
- Modular layers: frontend, API, services, ML, data.
- Consistent naming, type hints / TypeScript types.
- Automated tests (pytest for backend and ML; component tests for frontend) written alongside features.
- Documentation updated with code.

## 9. Portability and Deployment
- Containerized (Docker, Docker Compose); configuration through environment variables.
- The full deployment stack (API, frontend, database, Caddy) starts with one Docker Compose command; during development the API and frontend may be run directly.

## 10. Scalability
MVP targets a single instance and modest data volume. Structure (stateless API, separate ML module, relational DB) allows later scaling; no distributed infrastructure in MVP.

## 11. Observability (MVP-light)
Application logs and audit logs only. Model monitoring and drift detection are **LATER – NOT PART OF INITIAL MVP**.

## 12. Assumptions
- **A1:** Single-organization, single-region deployment.
- **A2:** Browser support: current versions of major browsers on desktop and tablet. Phones are not supported.
- **U1 (resolved):** access token lifetime is 30 minutes with no refresh token; password minimum is 12 characters (see `API_DESIGN.md`).
