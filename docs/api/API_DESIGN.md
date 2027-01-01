# CreditPulse – API Design (MVP)

**Status:** Phase 2 / Batch 5 – Draft for review. Design only: no code.
**Consistent with:** `DATABASE_DESIGN.md` (fields, constraints), `DATASET_SELECTION.md` (14 approved features, cash loans only), `ML_ARCHITECTURE.md` (prediction pipeline, SHAP), `USER_ROLES.md`.
Roles: **CA** = Credit Analyst, **AD** = Admin (AD can do everything CA can).

## 1. Backend Layers and Folder Structure
```
backend/
  app/
    main.py          # creates the app, registers routers, error handlers
    api/             # routers (HTTP only) + dependencies (current user, role check, pagination)
    core/            # configuration from environment, JWT and Argon2 helpers
    schemas/         # Pydantic request/response models (validation rules live here)
    services/        # business rules: auth, users, customers, risk assessment, dashboard, settings, audit
    repositories/    # all database access (SQLAlchemy); no business decisions
    models/          # SQLAlchemy table definitions (match DATABASE_DESIGN.md)
    database/        # engine/session handling, migrations (Phase 5)
ml/                  # shared feature code, training, inference (separate, no HTTP or DB access)
tests/               # unit, API and ML-parity tests
```
| Layer | Rule |
|---|---|
| Router | Parse request, check token and role, call one service, return schema. No SQL, no business rules |
| Service | Owns rules and transactions; calls repositories and the ML layer |
| Repository | Only place that talks to PostgreSQL |
| ML layer | Receives plain validated data, returns plain results (as approved in `SYSTEM_ARCHITECTURE.md`) |

## 2. Conventions
- Base path `/api/v1`; JSON; `Authorization: Bearer <token>`. Names use snake_case and match database columns.
- **Every request** checks the token *and* reloads the user from the database, so a deactivated user or changed role takes effect immediately (**approved**). The role in the token is not trusted alone. *This differs from the wording in `USER_ROLES.md` (role embedded in the token); that file is not edited here.*
- **Access token:** lifetime **30 minutes**. **No refresh token**: after expiry the user logs in again.
- **Time:** all timestamps are stored and returned in **UTC** (ISO 8601 with `Z`). The assessment date is the UTC date of the server at request time.
- **First Admin (one-time bootstrap):** created by a **command-line script** run once by the operator. The password is **typed at run time** (hidden prompt, entered twice), checked against the 12-character minimum, hashed with Argon2, and **never written in code, config files, `.env` or logs**. The script refuses to run if an Admin already exists and writes an audit entry. There is no default account. All later users are created by an Admin through `POST /users`.
- **Error body:** `{ "error": "<code>", "message": "<safe text>", "details": [...], "request_id": "..." }`. No stack traces.
- **Common errors (all protected endpoints):** 401 missing/invalid/expired token or inactive user; 403 role not allowed; 422 validation failure (field-level details); 500 unexpected error. Login and change-password may also return 429 (see below).
- Unknown request fields are rejected. Responses never contain `password_hash`.
- All create, update and login events write an `audit_logs` row (no passwords or full financial data). **403 denials are also logged** (user, route). Logging of read events (who viewed what) is **LATER – NOT PART OF INITIAL MVP**.
- **API documentation pages** (FastAPI's automatic `/docs` and the OpenAPI file) are **off in deployment**; they may be on in local development.

## 3. Endpoints
### Authentication
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| POST `/auth/login` | Public | `email`, `password` | 200: `access_token`, `token_type`, `expires_in` (1800 seconds), `user` (id, email, full_name, role) | 401 same message for wrong email, wrong password or inactive account; **429** too many failed attempts (see below), with a `Retry-After` header |
| GET `/auth/me` | CA, AD | – | 200: user | – |
| POST `/auth/logout` | CA, AD | – | 204; audit entry written | – (token is not revoked; it expires after 30 minutes. Known limit) |
| POST `/auth/change-password` | CA, AD | `current_password`, `new_password` | 204; audit entry written | 400 `invalid_current_password`; 422 new password shorter than 12 characters or same as current; 429 too many failed attempts |

**Failed-login limit (decided):** within the last **15 minutes**, at most **5 failed attempts per email** and **20 per IP address** are allowed. Beyond that, attempts get **429** with `Retry-After` until older failures age out of the window; refused attempts are not added to the count (my assumption). Each failure is written to `audit_logs` (`attempted_email`, `ip_address`, `created_at`, `user_id` empty) and the limit is calculated by counting recent rows, using the indexes in `DATABASE_DESIGN.md`. **The response is identical for unknown and known emails** (same 401 for a failed attempt, same 429 when limited), and unknown emails are counted too. **Wrong `current_password` attempts on change-password count towards the same per-email limit** (stored with the user's own email, and counted with login failures), and the IP limit applies to them too. Existing tokens stay valid until they expire after a password change (stateless tokens).

### Users
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| GET `/users` | AD | `page`, `page_size` | 200: page of users | – |
| POST `/users` | AD | `email`, `full_name`, `role`, initial `password` (minimum 12 characters) | 201: user | 409 email exists |
| GET `/users/{id}` | AD | – | 200: user | 404 |
| PATCH `/users/{id}` | AD | any of `full_name`, `role`, `is_active` | 200: user | 404; 409 if it would leave **no active Admin** |

No user deletion (deactivate only).

### Customers
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| POST `/customers` | CA, AD | `customer_ref`, `full_name`, `financial_profile` (fields in section 4) | 201: customer with profile. **Customer and profile saved in one transaction** | 409 `customer_ref` exists |
| GET `/customers` | CA, AD | `search`, `is_active`, `sort`, `page`, `page_size` (section 6) | 200: page of customers (id, customer_ref, full_name, is_active, latest risk category if any) | – |
| GET `/customers/{id}` | CA, AD | – | 200: customer, financial profile, latest prediction summary | 404 |
| PATCH `/customers/{id}` | CA, AD | `full_name` | 200 | 404; 409 inactive |
| PUT `/customers/{id}/financial-profile` | CA, AD | the **complete** profile (replaces the old one, so the employment rule is always checked on the full record) | 200 | 404; 409 inactive |
| POST `/customers/{id}/deactivate`, `/reactivate` | AD | – | 200 | 404 |

Deactivate/reactivate restricted to Admin is **approved**. Editing a profile never changes stored predictions.

### Predictions and Explanations
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| POST `/customers/{id}/predictions` | CA, AD | **No body.** Uses the customer's current stored profile | 201: `prediction` (id, customer_id, `probability`, `risk_category`, `thresholds_used` {medium, high}, `model_version` {id, label, target_definition}, `input_snapshot`, created_at) and `explanation` (below), plus a decision-support notice | 404 customer; 409 customer inactive; 422 profile cannot be scored; 503 no active model or model failed to load |
| GET `/customers/{id}/predictions` | CA, AD | `page`, `page_size` | 200: history, newest first (summary only) | 404 |
| GET `/predictions/{id}` | CA, AD | – | 200: stored prediction with snapshot | 404 |
| GET `/predictions/{id}/explanation` | CA, AD | – | 200: **stored** SHAP: `base_value`, `unit` (from model metadata), `contributions` [{`feature_name`, `shap_value`, `rank_by_impact`, `direction`: raises / lowers risk}], wording notice ("model contribution, not cause"). Read from `prediction_explanations`; never recomputed | 404 |

Predictions have **no update or delete endpoint**. The client cannot send its own inputs: the server builds the snapshot from the stored profile.

### Dashboard
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| GET `/dashboard/summary` | CA, AD | – | 200: `customers` {total, active}; `predictions` {total}; **`predicted`** {`customers_assessed` and `customers_not_assessed` (active customers only), risk distribution using each **active** customer's **latest** prediction, predicted high-risk count (active customers only), mean absolute SHAP per feature (latest predictions of active customers made by the active model version)}; **`observed_outcomes`** {`available: false`, message} (source unresolved, U5); `generated_at` (UTC) | – |

**Active customers only:** all risk figures (distribution, high-risk count, SHAP averages) exclude deactivated customers. `customers.total` and `customers.active` both remain visible, and `predictions.total` counts **all stored predictions** (decided), including those of deactivated customers.

Predicted and observed parts are always separate keys. Every value is computed from stored rows; empty data returns zero counts, not invented numbers.

### Settings and Administration
| Method and path | Role | Request | Success | Specific errors |
|---|---|---|---|---|
| GET `/settings/risk-thresholds` | CA, AD | – | 200: `threshold_medium`, `threshold_high`, `updated_at`, `updated_by` | – |
| PUT `/settings/risk-thresholds` | AD | `threshold_medium`, `threshold_high` | 200; applies to **future** predictions only; audit logged | 422 unless 0 < medium < high < 1 |
| GET `/audit-logs` | AD | `user_id`, `action`, `from`, `to`, `page`, `page_size` | 200: page of log entries | – |
| GET `/health` | Public | – | 200: service and model-loaded status, no sensitive data | – |

`/audit-logs` and `/health` are additions needed for FR-AUTH-5 and container checks.

## 4. Validation Rules (match `DATABASE_DESIGN.md`)
| Field | Rule |
|---|---|
| `email` | Valid format; unique, case-insensitive |
| `password` | **Minimum 12 characters** (applies to user creation, first-Admin script and change-password). No other composition rules are set; maximum length unresolved. Stored only as an Argon2 hash |
| `role` | `credit_analyst` or `admin` |
| `customer_ref` | Required, unique; length limit set at implementation |
| `full_name` | Required; **fictional names only** (notice in UI; cannot be enforced by code) |
| `income_total`, `loan_amount`, `loan_annuity` | Required numbers, **greater than 0**; no upper limit (outlier policy is Phase 3); no currency |
| `income_type` | Original dataset label: Working, Commercial associate, Pensioner, State servant, Student, Unemployed, Maternity leave |
| `education_type` | Secondary / secondary special, Higher education, Incomplete higher, Lower secondary, Academic degree |
| `housing_type` | House / apartment, With parents, Municipal apartment, Rented apartment, Office apartment, Co-op apartment |
| `owns_realty`, `owns_car` | Boolean |
| `occupation_type` | **Optional (null allowed)**; otherwise one of the dataset's 18 labels (full list in Phase 3 data dictionary) |
| `employment_start_date`, `no_employment_date` | **Exactly one:** a date, or `no_employment_date = true`; never both, never neither. Proposal: the date must not be in the future (compared with the UTC date) |
| Risk thresholds | 0 < `threshold_medium` < `threshold_high` < 1 |
| Not accepted | Age, gender, family status, family size, children count, contract type (excluded or constant); `EXT_SOURCE` fields |

The database repeats these as checks (defence in depth). Calculated features (employment length, indicator, ratios) are never accepted from the client.

## 5. Prediction Flow and Failure Handling
1. Authenticate and check role (401/403).
2. Load the customer with its profile in one consistent read (404; 409 if inactive). The snapshot is built from this single read, so a concurrent edit cannot mix old and new values.
3. Load the active model and current thresholds (503 if none, or if the model failed hash or version checks at startup).
4. Build inputs: assessment date = **UTC date** of the server; call the **shared feature module** (same code as training).
5. Preprocess, score, calibrate, map to a category; compute SHAP per original feature.
6. Sanity checks: probability within 0 to 1 and thresholds ordered. Failure means an error, not a saved record.
7. **One transaction:** insert prediction (with snapshot, thresholds, model version), all explanation rows, and the audit entry; commit; return 201.

**Failure rules:** any error before commit rolls back; **no partial prediction is stored**; the client gets a safe error with a `request_id` (details go to server logs). A failed attempt is logged in a *separate* audit entry (proposal). Repeated clicks create separate predictions, because idempotency is **unresolved**.

## 6. Pagination and Search
- **Pagination:** `page` (starts at 1) and `page_size` (default **20**, maximum **100**; approved). Response: `items`, `page`, `page_size`, `total`. Offset pagination is enough for MVP volumes; cursor pagination is LATER.
- **Search:** one `search` text parameter, case-insensitive partial match on `customer_ref` and `full_name` (uses the indexes in `DATABASE_DESIGN.md`). `is_active` filter defaults to active only.
- **Sort:** `created_at`, `customer_ref`, `full_name`; default newest first. Other values return 422.

## 7. Unresolved
- Whether a successful login resets the failure count (proposal: no).
- Maximum password length; how a forgotten password is handled (no self-service reset and no Admin reset endpoint in the MVP).
- Retention of `attempted_email` and IP address values in `audit_logs`.
- Prediction idempotency (repeated clicks create separate predictions).
- A failed prediction gets its own audit entry (proposal, not yet approved).
- Dashboard `observed_outcomes` stays empty until U5 is decided.
- Where the SHAP `unit` is stored (model metadata now; database field was raised in Batch 4).
