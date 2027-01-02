# CreditPulse – Technology Stack

**Status:** Approved (Phase 2, Batch 2; amended 2027-01-02)
**Based on:** the approved Batch 1 architecture (modular monolith, in-process ML layer, offline training, PostgreSQL, versioned artifacts). This document does not change it.

## 1. How to Read This
- **MVP** = needed for the first release. **LATER** = LATER – NOT PART OF INITIAL MVP.
- Each choice gives a reason, one alternative and the trade-off.

## 2. Choices

### Frontend
| Choice | Scope | Reason | Alternative | Trade-off |
|---|---|---|---|---|
| React + TypeScript | MVP | Popular, reusable components; TypeScript catches type mistakes early | Vue | Vue is simpler to learn, but React has a larger ecosystem and is common in job listings |
| Vite (build tool) | MVP | Fast dev server; standard for plain React apps | Next.js | Next.js adds server rendering we do not need, and more concepts |
| Tailwind CSS | MVP | Quick, consistent styling | Plain CSS / a component library | Long class lists in markup; less ready-made than a component library |
| Recharts | MVP | Simple React charts for the dashboard and SHAP bars | Chart.js | Recharts is React-native in style, but fewer chart types |
| Axios | MVP | Easy request/response handling and token headers | Built-in `fetch` | One extra dependency; `fetch` would also work |
| Vitest + React Testing Library | MVP | Works with Vite; fits the "component tests" requirement | Jest | Jest is older and more widely documented, but needs more setup with Vite |

### Backend
| Choice | Scope | Reason | Alternative | Trade-off |
|---|---|---|---|---|
| Python | MVP | Same language as the ML code, so the model runs inside the API | Java / Node.js | Python is slower per request, but ML integration is far simpler |
| FastAPI (+ Uvicorn server) | MVP | Automatic request validation and API docs; modern Python typing | Django REST Framework | Django has built-in admin and users, but is heavier and less suited to a custom ML layer |
| Pydantic | MVP | Input/output validation (requirement FR-CM-6, FR-CR-2) | Manual validation | None significant; it is built into FastAPI |
| SQLAlchemy (ORM) | MVP | Parameterized queries (SQL injection prevention); repository layer | Raw SQL | ORM hides some SQL; raw SQL gives more control |
| Alembic (migrations) | MVP | Tracks database schema changes in versions | Manual SQL scripts | Small learning cost |
| JWT (PyJWT, HS256) + Argon2 password hashing (library defaults) | MVP | Meets authentication requirements; Argon2 is a modern, memory-hard password hash; HS256 is enough because only the API signs and checks tokens | Server sessions; bcrypt; RS256 | JWTs cannot be easily revoked before expiry; short lifetimes needed. Argon2 uses more memory per login than bcrypt. HS256 means the signing secret must be kept private |
| pytest | MVP | Standard Python testing | unittest | None significant |

### Machine Learning (offline training and in-process inference)
| Choice | Scope | Reason | Alternative | Trade-off |
|---|---|---|---|---|
| scikit-learn | MVP | Pipelines keep preprocessing and model together (prevents leakage); baseline models | Custom code | None significant |
| pandas + NumPy | MVP | Standard data handling | Polars | Polars is faster, but less familiar and less integrated |
| XGBoost | **Offline comparison only (excluded from runtime deployment)** | Evaluated in Phase 4.2; very small difference vs scikit-learn `HistGradientBoostingClassifier` (`+0.0013` Val ROC-AUC, tied Brier), so **excluded from deployment runtime requirements** | scikit-learn `HistGradientBoostingClassifier` | Keeps runtime container smaller and avoids an extra native dependency for Joblib |
| SHAP | MVP | Required explanation method | LIME | LIME is simpler but less stable; SHAP can be slow for some models |
| Joblib (model and preprocessor files) | MVP | Simple versioned artifacts; standard for scikit-learn objects | ONNX | ONNX is portable but adds conversion work. Joblib files can run code when loaded, so **only our own files, created by our own pipeline, may ever be loaded** |

### Data and Platform
| Choice | Scope | Reason | Alternative | Trade-off |
|---|---|---|---|---|
| PostgreSQL | MVP | Reliable relational database with constraints and good aggregate queries for the dashboard | SQLite | SQLite needs no server, but is weaker for multi-user access. Good for quick tests only |
| Git + GitHub | MVP | Version control and history | GitLab | Equivalent; GitHub is the project brief's choice |
| **MLflow** | **LATER – NOT PART OF INITIAL MVP** – see section 3 | Tracks experiments | A results file (JSON/CSV) plus a model-version table | MLflow is a full tool to run; a simple record is easier but has less comparison UI |
| **Docker + Docker Compose** | **MVP (partly)** – see section 3 | Same setup on every machine | Manual installs | Extra tool to learn; slower on Windows |
| **Caddy (reverse proxy)** | **MVP, deployment only (Phase 8)** | Terminates HTTPS, serves the built frontend, forwards API calls, sets security headers and the CSP; keeps the API and database off the public network | Nginx | Caddy is simpler to configure; Nginx is more widely used. Not used in local development. Version to be verified from official documentation before pinning |
| Message queue, cache, Kubernetes, cloud services | LATER | Not needed at MVP size | – | – |

## 3. The Two Questions You Asked
**Is MLflow needed for the MVP? No.**
- It is used only offline during training (it never runs in the prediction path), so the MVP app works without it.
- The MVP needs only a model-version record (already in the architecture) and a saved metrics file.
- **Decision: MLflow is LATER – NOT PART OF INITIAL MVP.**

**Is Docker needed for the MVP? Partly.**
- Needed: Docker Compose to run PostgreSQL (and later the full app) the same way everywhere, and it is a Phase 8 deliverable.
- Not needed: developing the API and frontend inside containers. They can run directly on your machine during Phases 5 and 6.
- Trade-off: containers improve repeatability, but add setup effort and Windows overhead.

## 4. Versions
Versions below are the latest releases **reported by web search of the official registries and project pages on 2027-01-02**. I could not open the registries directly, so treat them as *reported, not confirmed*. Before Phase 5 starts, the real versions must be pinned from the registry and recorded in lock files.

| Component | Reported latest | Confidence |
|---|---|---|
| Python | 3.15.3 (approved project target: **Python 3.13**; verified locally on 3.13.5) | Medium |
| FastAPI | 0.170.9 | Medium |
| Pydantic | 2.14.4 | Medium |
| SQLAlchemy | 2.1.10 (2.0 series: 2.0.59) | Medium |
| Uvicorn | 0.58.0 | Medium |
| scikit-learn | 1.10.0 | Medium |
| XGBoost | 3.5.0 | Medium |
| SHAP | 0.54.1 | Medium |
| pytest | 9.2.0 | Low (third-party source) |
| MLflow | 3.19.0 | Medium |
| PostgreSQL | 19 current; 15 to 19 supported | Medium |
| React | 19.3.1 | Medium |
| TypeScript | 7.1.2 | Low: major version is recent, check compatibility with tools |
| Vite | 8.4.6 | Medium |
| Tailwind CSS | 4.3.5 | Medium |
| Recharts | 3.11.3 | Low (third-party source) |
| Vitest | 5.1.2 | Medium |
| Node.js LTS | 26.15.1 | Low (third-party source) |
| Docker Engine / Compose | 29.10.2 / 5.8.1 | Low (third-party sources) |

**Version policy (approved):** prefer stable, widely used releases over the newest; make sure ML libraries support the chosen Python version (they often lag a new Python release); pin exact versions. PostgreSQL: choose a supported major version rather than automatically the newest.

## 5. Assumptions and Unresolved Decisions
- **U1 (resolved for Python):** **Python 3.13** is accepted (verified locally on 3.13.5 with Phase 3 packages pinned in `requirements.txt`; full ML-library install check with XGBoost and SHAP runs in Phase 4.1). PostgreSQL version to pin is still unresolved.
- **U2 (resolved):** `HistGradientBoostingClassifier` (scikit-learn) approved in Phase 4.2; `xgboost` is kept out of deployment runtime requirements.
- **U3:** Argon2 library (name to be chosen at implementation) and Caddy version to pin (check official documentation).
