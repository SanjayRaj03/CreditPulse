# CreditPulse – Security and Data Flow (MVP)

**Status:** Phase 2 / Batch 7 – Draft for review. Design only: no code, no testing yet.
**Based on:** `API_DESIGN.md`, `DATABASE_DESIGN.md`, `FRONTEND_ARCHITECTURE.md`, `ML_ARCHITECTURE.md`, `NON_FUNCTIONAL_REQUIREMENTS.md`, `USER_ROLES.md`.
**No compliance claim:** this design lists good security practice. It does **not** claim compliance with any law or standard, and none has been assessed.
**MVP rule:** the MVP must hold **only fictional or public-dataset data, never real personal data** (see section 9). Anything not in the MVP is marked **LATER – NOT PART OF INITIAL MVP**.

## 1. Trust Boundaries
- **Untrusted:** the user's browser and everything it sends (inputs, tokens, headers, IP address).
- **Trusted server zone:** Caddy reverse proxy, API, PostgreSQL, model artifact folder. In deployment **only Caddy is reachable from outside**; the API and database are on an internal network and the database port is **not** published to the host.
- **Offline training environment:** writes model artifacts; never reachable from the internet.
- **Rule:** every crossing from untrusted to trusted is validated (token, role, schema). The frontend is never trusted.

## 2. Data Flow Diagrams
**Login**
```mermaid
flowchart LR
    subgraph U["UNTRUSTED: browser"]
        B["Login form"]
    end
    subgraph T["TRUSTED: server zone"]
        A["API: rate-limit check"]
        D[("PostgreSQL: users, audit_logs")]
    end
    B -->|"1 email + password over HTTPS"| A
    A -->|"2 count recent failures by email and IP"| D
    A -->|"3 Argon2 verify; write audit row"| D
    A -->|"4 30-minute token, or 401 / 429"| B
```
**Customer creation**
```mermaid
flowchart LR
    subgraph U["UNTRUSTED: browser"]
        F["Borrower form"]
    end
    subgraph T["TRUSTED: server zone"]
        R["Router: token, reload user, role, schema validation"]
        S["Service: one transaction"]
        D[("customers + financial_profiles + audit_logs")]
    end
    F -->|"1 JSON + Bearer token"| R --> S -->|"2 commit together or roll back"| D
    S -->|"3 201 or 409 / 422"| F
```
**Prediction**
```mermaid
flowchart LR
    subgraph U["UNTRUSTED: browser"]
        P["Assess risk (no inputs sent)"]
    end
    subgraph T["TRUSTED: server zone"]
        R["Router: token, role"]
        S["Risk service"]
        D[("PostgreSQL")]
        ML["ML layer: in-process"]
    end
    ART[/"Model files: read-only to API"/]
    P -->|"1 POST, no body"| R --> S
    S -->|"2 read stored profile, thresholds, active model"| D
    ART -->|"loaded at startup after hash check"| ML
    S -->|"3 validated plain data"| ML -->|"4 probability + SHAP"| S
    S -->|"5 one transaction: prediction, snapshot, SHAP, audit"| D
    S -->|"6 result"| P
```
**Dashboard**
```mermaid
flowchart LR
    subgraph U["UNTRUSTED: browser"]
        DB1["Dashboard page"]
    end
    subgraph T["TRUSTED: server zone"]
        R["Router: token, role"]
        S["Dashboard service: read-only aggregates"]
        D[("predictions, customers")]
    end
    DB1 -->|"GET + Bearer token"| R --> S --> D
    S -->|"counts only, predicted and observed kept separate"| DB1
```

## 3. Role Permissions (matches `API_DESIGN.md`)
| Endpoint | Public | Credit Analyst | Admin |
|---|:-:|:-:|:-:|
| POST `/auth/login`, GET `/health` | ✔ | ✔ | ✔ |
| GET `/auth/me`, POST `/auth/logout`, POST `/auth/change-password` | – | ✔ | ✔ |
| `/users` (list, create, read, update) | – | – | ✔ |
| `/customers` create, list, read, edit, replace profile | – | ✔ | ✔ |
| `/customers/{id}/deactivate`, `/reactivate` | – | – | ✔ |
| Predictions: create, history, read, explanation | – | ✔ | ✔ |
| GET `/dashboard/summary` | – | ✔ | ✔ |
| GET `/settings/risk-thresholds` | – | ✔ | ✔ |
| PUT `/settings/risk-thresholds` | – | – | ✔ |
| GET `/audit-logs` | – | – | ✔ |

Any other combination returns 401 (no valid user) or 403 (wrong role). All analysts can see all borrowers (approved assumption); there is no per-analyst data separation.

## 4. Passwords, Tokens, Rate Limiting, Logout
| Topic | Design |
|---|---|
| Passwords | Argon2 hash only, using the Argon2 library's **default settings** (decided); minimum 12 characters; no other composition rules; no breach-list check (LATER) |
| Token | JWT (PyJWT), **HS256** (decided), 30-minute expiry, no refresh. The accepted algorithm is fixed in code, never taken from the token. The signing key is a random secret of at least 256 bits from the environment, used only by the API |
| Each request | Token verified, then the user's role and active status reloaded from the database |
| Login limit | Failures are counted in `audit_logs` over the last **15 minutes**: **5 failures per email** and **20 failures per IP address**. At the limit, further attempts get 429 with `Retry-After` (refused attempts are not added to the count). **Wrong `current_password` attempts in change-password also count towards the email limit.** Responses are identical for known and unknown emails |
| Logout limits | Logout does **not** revoke the token; change-password does not invalidate existing tokens. A stolen token works until it expires (at most 30 minutes). Deactivating the user stops it immediately. A token denylist or token version is LATER |
| CSRF | Not applicable: the token is sent in a header, not a cookie |
| Multi-factor login | LATER |

## 5. Threat Table
| Threat | Mitigation | Remaining risk |
|---|---|---|
| **XSS** | React text rendering, no raw HTML, CSP at deployment, 30-minute token, few dependencies | A successful XSS can read the `sessionStorage` token for up to 30 minutes; a vulnerable dependency can bypass the policy |
| **SQL injection** | ORM with parameterized queries; schema validation; allowed-value lists; search characters `%` and `_` escaped; any hand-written SQL reviewed | A future developer using string-built SQL |
| **Broken access control** | Server-side role check on every endpoint; user reloaded each request; client cannot send prediction inputs; unknown fields rejected; last-Admin guard; tests per endpoint and role | Any analyst sees all borrowers by design; a missed role check on a new endpoint |
| **Brute force** | Argon2, 12-character minimum, limits by email and IP, generic responses | Attackers using many IP addresses; the email limit can lock out a real user (availability trade-off); IP limits depend on Caddy passing the real client address, and the API trusting that header only from Caddy; a shared counter lets someone with a stolen token lock the owner out of login; Argon2 is itself a load risk |
| **Leaked secrets** | Secrets only in environment variables; `.env` ignored by Git; `.env.example` holds placeholders only; no secrets in the frontend (only the API address); first-Admin password typed at run time; no secrets in Docker images | Anyone with access to the host or container environment sees them; no secrets manager or scanning in the MVP (LATER) |
| **Unsafe model files** | Only files from our own pipeline; SHA-256 checked before loading; artifact folder read-only for the API; never load uploads | The hash is stored in the same database as other data, so it protects against corruption and mix-ups, not against an attacker who controls both; compromised training machine or Python packages |
| **Sensitive data in logs** | Never log passwords, tokens, `Authorization` header, request bodies or input snapshots; log request ID, user ID, route and status only; SQL statement logging off in deployment; audit `details` carry field names, not values | Search text appears in URL query strings and web-server access logs; `attempted_email` may contain a mistyped password; developer mistakes; logs are unencrypted files |

## 6. Secrets, CORS, HTTPS, Headers
- **Environment variables (names only):** database URL and password, JWT signing secret, allowed CORS origin, token lifetime, deployment mode. Real values only in an untracked `.env`; `.env.example` contains fake placeholders. Rotating the JWT secret logs everyone out (acceptable).
- **CORS:** in deployment, frontend and API share **one origin**, so CORS is not needed. In development, allow only the exact frontend dev address, never `*`.
- **HTTPS:** required for every non-local deployment, terminated by **Caddy** (certificate method unresolved); local development may use HTTP. HSTS only when real HTTPS exists.
- **Security headers (deployment):** Content-Security-Policy (no inline or foreign scripts, no framing), `X-Content-Type-Options: nosniff`, Referrer-Policy, Permissions-Policy, and `Cache-Control: no-store` on API responses that contain personal data.
- **Caddy (deployment only, decided):** serves the built frontend, forwards API requests to the API over the internal network, terminates HTTPS, and sets the security headers and CSP. It passes the client IP address to the API, which trusts that header only from Caddy. It is not used in local development.
- **Other:** FastAPI's automatic API documentation pages are **off in deployment** (decided). Database port not exposed. Database user for the API has no permission to change table structure (LATER: separate migration user).

## 7. Audit Logging
| Recorded | Not recorded |
|---|---|
| Login success and failure (attempted email, IP), logout, password change | Passwords, hashes, tokens |
| User create, role change, activate/deactivate | Full financial values (only names of changed fields) |
| Customer create, update, profile replace, deactivate/reactivate | Input snapshots and SHAP values (they live in predictions) |
| Prediction created (IDs, model version); failed attempt (proposal) | **Read events:** who viewed which borrower, list or dashboard views (**LATER**) |
| Threshold change (old and new values); first-Admin script run; **403 access denials** (user, route; decided) | Request bodies; 401 responses other than failed logins |

Audit rows are append-only by **application rule only**; someone with database access could alter them. Tamper-evidence is LATER.

## 8. Backup, Retention, Personal Data (MVP)
| Topic | MVP approach |
|---|---|
| Backups | Regular PostgreSQL dump, stored **outside** the database container, with access restricted (it contains password hashes and all records). Model artifacts are backed up with it (predictions refer to model versions). One restore is tested before any demo. Backups are **manual** (decided). |
| Personal data held | `customer_ref`, `full_name` (fictional only), user `email`/`full_name`, IP addresses, `attempted_email`; financial profile values are sensitive |
| Retention | Predictions, customers and audit rows are kept indefinitely in MVP (nothing is deleted). `attempted_email`/IP retention is unresolved (U9). Deletion on request is **not supported**; therefore **real personal data must not be loaded** until retention and erasure rules exist |
| Minimization | No age, gender, family or address stored; the Home Credit file is used for training only, and its rows are not loaded into the application |
| Encryption | In transit: HTTPS in deployment. At rest: rely on the host disk only; database or field encryption is LATER |

## 9. Conflicts Found Earlier – Now Resolved
| # | Conflict | Resolution (where changed) |
|---|---|---|
| 1 | NFR-SEC-1 said "bcrypt or Argon2" | Now Argon2 (`NON_FUNCTIONAL_REQUIREMENTS.md`) |
| 2 | `USER_ROLES.md` matrix omitted some permissions | Added change own password, Admin-only borrower deactivation, and Analyst read of thresholds (`USER_ROLES.md`) |
| 3 | No reverse proxy in the stack | **Caddy** added for deployment (`TECHNOLOGY_STACK.md`, `SYSTEM_ARCHITECTURE.md`) |
| 4 | API docs pages not addressed | Off in deployment (`API_DESIGN.md`) |
| 5 | 403 denials and reads not audited | 403 denials are logged; read-event logging is LATER (`API_DESIGN.md`, this file) |
| 6 | Artifact folder not stated as read-only for the API | Added (`ML_ARCHITECTURE.md`) |

## 10. Unresolved
- Caddy certificate method and version to pin (check official documentation before Phase 8); Argon2 library name (defaults are used; check them against current guidance when chosen).
- Whether a successful login resets the failure count (proposal: no; simple sliding window).
- Backup storage location; retention periods for audit rows, `attempted_email` and IP addresses.
- Real personal data stays out of the MVP until retention and erasure rules exist.
