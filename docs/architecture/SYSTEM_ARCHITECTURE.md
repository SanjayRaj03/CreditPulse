# CreditPulse – System Architecture (High-Level)

**Status:** Phase 2 / Batch 1 – Draft for review
**Scope:** MVP only (Customer Management, Risk Prediction, SHAP Explainability, Main Dashboard + Auth/RBAC). LATER features are not designed here.
**Field-agnostic:** borrower fields and model features are unresolved until Phase 3; this document does not assume any.
Technology names are *working assumptions* carried from the project brief; they are finalized in Batch 2.

## 1. Architectural Style
| Decision | Choice | Why | Alternatives | Trade-off |
|---|---|---|---|---|
| Overall style | **Modular monolith** backend (one deployable API with clear internal layers) | Simple to build, test, debug and deploy for an MVP; boundaries still allow later extraction | Microservices; serverless | Microservices scale independently but add network, deployment and debugging complexity not justified by MVP load |
| ML serving | **In-process library** inside the API; model loaded once at startup from saved artifacts | No extra service or network hop; meets "never train on request" | Separate model-serving service; managed ML endpoint | Less independent scaling and a model update needs an API restart/redeploy |
| Client/server | **Single-page app + REST/JSON API** | Clear frontend/backend boundary; standard and testable | Server-rendered pages; GraphQL | Two codebases to maintain; REST is simpler than GraphQL for fixed MVP screens |
| Data store | **One relational database** | Structured, relational, transactional data with integrity constraints | NoSQL; files | Less flexible schema, but integrity matters for financial records |
| Model artifacts | **Versioned files on disk/volume**, referenced by a model-version record in the DB | Simple and reproducible | Object storage; model registry | No fancy registry in MVP; manual discipline needed |
| Training | **Offline** pipeline, separate from the API | Keeps prediction stable and fast; reproducible | Train on demand | Requires a manual step to publish a new model |

## 2. System Architecture Diagram
```mermaid
flowchart TB
    U["Credit Analyst / Admin (browser)"]
    subgraph FE["Frontend Layer - SPA"]
        UI["Pages and components"]
        API_C["HTTP client + auth token handling"]
    end
    subgraph BE["Backend Layer - API (modular monolith)"]
        RT["API routers: auth, users, customers, predictions, dashboard"]
        SEC["Security: JWT validation + role check + input validation"]
        SVC["Services: customer, risk assessment, dashboard, user/audit"]
        REPO["Repositories (data access)"]
        subgraph ML["ML Layer (library, loaded at startup)"]
            PRE["Preprocessing pipeline"]
            MOD["Model + risk thresholds"]
            SHP["SHAP explainer"]
        end
    end
    DB[("PostgreSQL: users, customers, predictions, explanations, model versions, audit log, settings")]
    ART[/"Model artifact store: versioned model, preprocessor, metadata"/]
    subgraph OFF["Offline ML pipeline (not part of runtime API)"]
        TR["Data prep, training, evaluation, calibration, explainability"]
    end
    U --> UI --> API_C -->|"HTTPS"| PROXY["Caddy reverse proxy (deployment): HTTPS, security headers, serves built frontend"] -->|"internal network: REST/JSON + JWT"| RT
    RT --> SEC --> SVC
    SVC --> REPO --> DB
    SVC --> PRE --> MOD --> SHP
    ART -->|"loaded at startup"| ML
    TR -->|"writes versioned artifacts"| ART
    TR -.->|"registers model version"| DB
```

## 3. Layers and Responsibilities
| Layer | Responsibility | Must NOT |
|---|---|---|
| Reverse proxy (deployment only) | Caddy: terminate HTTPS, serve the built frontend, forward API requests, set security headers and CSP, pass the client IP address | Contain business logic |
| Frontend | Render pages, collect input, call API, show loading/empty/error states | Contain business rules or be trusted for security |
| API routers | Map HTTP to service calls, schema validation (request/response) | Contain business logic or SQL |
| Security | Authenticate JWT, enforce role per endpoint, write audit events | Rely on UI hiding |
| Services | Business rules: create customer, run assessment, build dashboard figures, manage users | Know about HTTP details |
| Repositories | All database reads/writes via ORM | Contain business decisions |
| ML layer | Transform features, predict probability, map to category, compute SHAP | Train models, access HTTP or DB directly |
| Database | Persist state with constraints | Store plaintext passwords |
| Offline pipeline | Train, evaluate, calibrate, save artifacts | Run inside request handling |

**Rule:** dependencies point downward only (router → service → repository/ML). The ML layer is passed plain data and returns plain results, so it is testable without a database.

## 4. How Components Communicate
1. **Browser ↔ API:** REST over HTTP(S), JSON bodies, `Authorization: Bearer <JWT>` header.
2. **Router ↔ Service:** in-process function calls with validated schema objects.
3. **Service ↔ Database:** through repositories using an ORM (parameterized queries).
4. **Service ↔ ML layer:** in-process call with a validated input object; returns probability, category inputs and SHAP values.
5. **Offline pipeline → Runtime:** only through versioned artifacts plus a model-version record. There is no live link.

## 5. Data Flow Diagram – Risk Prediction (core flow)
```mermaid
sequenceDiagram
    actor A as Analyst
    participant F as Frontend
    participant R as API Router + Security
    participant S as Risk Assessment Service
    participant DB as PostgreSQL
    participant M as ML Layer
    A->>F: Request prediction for borrower
    F->>R: POST prediction request + JWT
    R->>R: Validate token, role, request schema
    R->>S: assess(borrower_id)
    S->>DB: Load borrower data + active model version + thresholds
    S->>S: Build input snapshot from current borrower data
    S->>M: Validate against model schema, preprocess, predict
    M-->>S: Probability of default
    S->>M: Compute SHAP explanation
    M-->>S: Feature contributions
    S->>S: Map probability to category via thresholds
    S->>DB: Store prediction + input snapshot + model version + explanation + audit event (one transaction)
    S-->>R: Result
    R-->>F: Probability, category, explanation, timestamp, model version
    F-->>A: Result page with disclaimer (decision support, not causation)
```
If any step fails, nothing is stored and a safe error is returned.

## 6. Dashboard Data Flow
```mermaid
flowchart LR
    DBp[("predictions")] --> Q1["Aggregate queries"]
    DBo[("labelled observed outcomes, if any")] --> Q1
    Q1 --> P["Section: Model Predictions (predicted)"]
    Q1 --> O["Section: Observed Outcomes (actual)"]
    P --> D["Dashboard API response"]
    O --> D
    D --> FE2["Frontend: two separately labelled sections"]
```
Aggregates are computed by the database from stored rows. Predicted and observed data are never merged into one metric. Source of observed outcomes is **unresolved** (U5 in the functional requirements).

## 7. Prediction Workflow – Key Rules
- The input snapshot is taken at request time and stored immutably with the prediction; later edits to the borrower do not change it.
- Preprocessing used at inference is the same fitted artifact produced at training (fitted on training data only).
- The active model version and risk thresholds are read from the database; thresholds are configurable by Admin.
- Each prediction stores the model version so its explanation can be reproduced.

## 8. Extensibility (without building it now)
| Future need (LATER) | Where it plugs in |
|---|---|
| Model monitoring / retraining | Offline pipeline + new service reading the `predictions` table |
| Extra roles | Extend role checks in the Security layer |
| Bureau integrations | New adapter behind a service interface |
| Reporting | New service and router using existing repositories |
| Separate ML service | Replace the in-process ML call with a client that has the same interface |

## 9. Assumptions and Unresolved Decisions
- **A1:** Single-organization, single-instance deployment.
- **A2:** SHAP cost per prediction is acceptable synchronously; to be measured in Phase 4.
- **Decided:** SHAP values are stored with each prediction (shown in the diagrams).
- **U2:** Artifact storage location and backup approach (local volume assumed).
- **U3:** Model update procedure (restart vs hot reload); MVP assumes restart.
- **U4:** Whether a "loan application" is a separate entity (database batch).
- **Decided:** MLflow is LATER – NOT PART OF INITIAL MVP.
