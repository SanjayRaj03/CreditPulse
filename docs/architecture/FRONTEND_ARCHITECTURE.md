# CreditPulse – Frontend Architecture (MVP)

**Status:** Phase 2 / Batch 6 – Draft for review. Design only: no code.
**Consistent with:** `API_DESIGN.md` (endpoints, validation, errors), `USER_ROLES.md`, `DATABASE_DESIGN.md`, `ML_ARCHITECTURE.md` (SHAP), `TECHNOLOGY_STACK.md` (React, TypeScript, Vite, Tailwind, Recharts, Axios, Vitest).
The frontend only displays and collects data. **Security and business rules are enforced by the API**; hiding a button is never the control.
Pages for reports, model performance and portfolio monitoring are **LATER – NOT PART OF INITIAL MVP**.

## 1. Pages, Routes and Roles
| Route | Page | CA | AD | API calls |
|---|---|:-:|:-:|---|
| `/login` | Login (public) | ✔ | ✔ | POST `/auth/login` |
| `/dashboard` (default after login) | Main Dashboard | ✔ | ✔ | GET `/dashboard/summary` |
| `/customers` | Customer list and search | ✔ | ✔ | GET `/customers` |
| `/customers/new` | Register borrower | ✔ | ✔ | POST `/customers` |
| `/customers/:id` | Customer detail: profile, prediction history, **Assess risk** button; Deactivate/Reactivate (Admin only) | ✔ | ✔ | GET `/customers/{id}`, GET `/customers/{id}/predictions`, POST `/customers/{id}/predictions`, POST `/customers/{id}/deactivate` or `/reactivate` (AD) |
| `/customers/:id/edit` | Edit name and financial profile | ✔ | ✔ | GET `/customers/{id}`, PATCH `/customers/{id}`, PUT `/customers/{id}/financial-profile` |
| `/predictions/:id` | Prediction result + SHAP explanation | ✔ | ✔ | GET `/predictions/{id}`, GET `/predictions/{id}/explanation`, GET `/settings/risk-thresholds` |
| `/account/password` | Change password | ✔ | ✔ | POST `/auth/change-password`, POST `/auth/logout` |
| `/admin/users` | User list, create, edit role/active | – | ✔ | GET/POST `/users`, PATCH `/users/{id}` |
| `/admin/settings` | Risk thresholds (view for CA through the prediction page; edit here) | – | ✔ | GET/PUT `/settings/risk-thresholds` |
| `/admin/audit-log` | Activity log | – | ✔ | GET `/audit-logs` |
| `/forbidden`, `*` | 403 and 404 pages | ✔ | ✔ | – |

**Decisions:** the brief's separate "Risk Assessment", "Prediction Details" and "Explainable AI" pages are merged into one `/predictions/:id` page (one API result, one story, fewer screens). Assessment starts from the customer page because a prediction always belongs to a customer. Admin-only routes are wrapped in a role guard that redirects to `/forbidden`.

## 2. Folder Structure and Reusable Components
```
frontend/src/
  app/         # router, route guards, providers (auth), app shell
  pages/       # one folder per page above
  components/  # reusable pieces (below)
  services/    # Axios instance + one file per API group (auth, users, customers, predictions, dashboard, settings)
  hooks/       # useAuth, useApi (fetch + loading/error), usePagedQuery
  types/       # TypeScript types matching API responses
  utils/       # formatting (amounts, dates), constants (allowed labels, feature display names)
```
| Component group | Examples |
|---|---|
| Layout | AppShell, Sidebar (shows only links the role can use), PageHeader |
| Data display | DataTable, Pagination, StatCard, RiskBadge (text label plus colour), AmountDisplay, KeyValueList |
| Forms | FormField, SelectField, DateField, RadioGroup, SubmitButton (disabled while saving) |
| Feedback | LoadingSkeleton, EmptyState, ErrorState, Alert, ConfirmDialog, DisclaimerNotice |
| Charts (Recharts) | ShapBarChart, RiskDistributionChart |

Feature display names (14 approved features) live in one constants file and are tested against the API's feature names.

## 3. Forms and Validation
Client checks are for convenience and must **match `API_DESIGN.md`**; the server is the authority and its 422 `details` are shown next to the matching fields.
| Form | Rules |
|---|---|
| Borrower (create/edit) | `customer_ref` required; `full_name` required, notice "use fictional names only"; `income_total`, `loan_amount`, `loan_annuity` required numbers > 0 (no upper limit); `income_type`, `education_type`, `housing_type` selected from the original dataset labels; `owns_realty`, `owns_car` yes/no; `occupation_type` optional (includes a "Not stated" choice that sends null) |
| **Employment rule** | A two-option choice: **"Employment start date"** (shows a date field) or **"No employment date"** (hides and clears the date). **Exactly one** must be chosen: a date is sent with `no_employment_date = false`, or `no_employment_date = true` with no date. Never both, never neither. The date cannot be in the future (UTC date; the server makes the final decision) |
| Never shown or sent | Age, gender, family status, family size, children, contract type, `EXT_SOURCE`, and any calculated feature (ratios, employment length, indicator) |
| Change password | `new_password` at least 12 characters and different from the current one; 400 shows "current password is incorrect" |
| Create user (Admin) | Valid email, role choice, password at least 12 characters |
| Risk thresholds (Admin) | 0 < medium < high < 1 |
| Login | No password rules client-side; a generic failure message |

Amounts are shown and entered **without any currency symbol**, with **thousands separators** and **at most two decimal places** (comma for thousands, period for decimals, fixed for every user). Entries with more than two decimals are rejected with a field message. A note says amounts are in dataset units and the currency is not specified. One `AmountDisplay` component formats every amount, so no local format can hint at a currency. *The server rule on decimals is not yet in `API_DESIGN.md`, and the database column scale is not specified (see section 10).*

**Dates and times:** timestamps arrive from the API in UTC and are shown in the **user's local time with a time-zone label** (for example "14:05 IST"). The employment start date is a calendar date and is shown exactly as stored, with no time-zone shift.

**Devices:** **desktop and tablet only** (decided). The layout is responsive between those sizes; phone screens are not designed or tested.

## 4. Authentication, Token Storage and Errors
| Step | Behaviour |
|---|---|
| Login | POST `/auth/login`; token kept for the session; user details loaded from `/auth/me` |
| Every request | One Axios instance adds `Authorization: Bearer <token>` |
| **401** (except on the login call) | Clear token, go to `/login` with a "session expired" message and the return address. Tokens last **30 minutes** and there is **no refresh**, so users re-login; unsaved form data is lost (warning on long forms is LATER) |
| **403** | Show a "not permitted" state; no logout |
| **429** on login | Show "Too many attempts, try again later" using the `Retry-After` time; the message is the same for any email |
| **422** | Field-level messages from `details` |
| Logout | POST `/auth/logout`, then clear token and state |

**Token storage trade-off**
| Option | Pro | Con |
|---|---|---|
| Memory only | Safest against stolen storage | Page refresh logs the user out |
| **`sessionStorage` (decided)** | Survives refresh; cleared when the tab closes | Readable by any script on the page (XSS). Each tab needs its own login |
| `localStorage` | Survives restarts | Same XSS exposure, and lives longer after the user leaves |
| HttpOnly cookie | Script cannot read it | Needs CSRF protection and **changes the approved API design** (Bearer header); not done without your approval |

**XSS risk (documented):** if an attacker ever gets their script to run inside the CreditPulse page (cross-site scripting), that script can read the token from `sessionStorage` and act as the user until it expires. `sessionStorage` gives no protection against this; it only limits how long the token lives in the browser.

**Mitigations (decided):**
1. **No raw HTML rendering:** all data is rendered as text by React, and `dangerouslySetInnerHTML` is not used. Borrower names and other user-entered text are never interpreted as HTML.
2. **Content Security Policy at deployment:** the web server sends a CSP header that blocks inline scripts and scripts from other origins. It is set in Phase 8 (deployment), so it is **not active during local development**. The exact policy is unresolved.
3. **30-minute token expiry**, no refresh token, so a stolen token stops working quickly.
4. Minimal third-party packages; nothing sensitive (borrower data, passwords) stored in the browser; no tokens in logs or URLs; the user's role comes from `/auth/me`, not from the token.

*Limits:* a CSP reduces but does not remove XSS risk, and a stolen token is usable for up to 30 minutes; logout does not revoke it (see `API_DESIGN.md`).

## 5. State Management (simplest possible)
| State | Where |
|---|---|
| Logged-in user and token | One React Context (`AuthProvider`) |
| Server data (lists, details, dashboard) | Component state loaded by a small `useApi` hook; reloaded after changes |
| Form data | Local component state |
| Search, page, sort | **URL query parameters**, so refresh and back work |
| Theme, global store | None. No Redux |
*Decision: TanStack Query is **not added**.* Server data uses the small `useApi` hook. The trade-off is that caching, retries and duplicate-request handling are not automatic; each page reloads its data after a change.

## 6. Loading, Empty and Error States
| Situation | Display |
|---|---|
| Loading | Skeleton or spinner; buttons disabled while saving (this also prevents double prediction clicks) |
| Customers: none | "No customers yet" with a Register button |
| Search without results | "No customers match your search" with a clear-search action |
| History: none | "No predictions yet for this borrower" |
| Dashboard: no data | Zero counts, "not assessed" count shown; never placeholder values |
| Observed outcomes | "No observed outcome data" (from `available: false`) |
| Network or 500 | ErrorState with a safe message, a Retry button and the `request_id` |
| 503 on prediction | "No active model is available; contact an Admin" |
| 409 inactive customer | "This customer is deactivated" |

## 7. Prediction and SHAP Display
- **Prediction page shows:** probability, risk category (text badge), thresholds used, model version, target definition, timestamp, and the notice "decision support, not a lending decision". The inputs shown come from the **stored snapshot** ("as at this prediction"), which may differ from the current profile.
- **Probability wording:** "Predicted probability of payment difficulties (Home Credit definition)". Never "default", never "actual".
- **SHAP chart:** horizontal bars per original feature, ordered by `rank_by_impact`; bars right of centre are labelled **"raises risk"**, left **"lowers risk"** (text and shape, not colour alone). **Length is relative to the largest contribution in that one prediction.** The chart shows **no numeric SHAP values and no percentage points**, and bars are not comparable between predictions. The feature value from the snapshot appears beside each name.
- **Notice under the chart:** "Model contribution, not cause. Bars show relative influence on the model's score, not changes in probability."
- A screen-reader table gives the same information (feature, direction, rank).

## 8. Dashboard Display
- **Two separate panels** with different headings and styling:
  1. **"Model predictions (predicted)":** not-assessed count, risk distribution (latest prediction per **active** customer), "Predicted high risk" count, and relative feature influence for the active model.
  2. **"Observed outcomes (actual, from labelled data)":** empty state until a source exists (U5).
- Stat cards (customers total/active, **all** stored predictions) sit above the panels. Predicted and observed values never share a chart or card, and a prediction is never labelled "default".

## 9. Testing (Vitest and React Testing Library)
Role guards and nav links per role; employment rule (both cases, neither, both); amounts without currency symbols; 401 redirect; 429 message; SHAP chart shows no numbers and has the notice; dashboard panels stay separate; empty and error states.

## 10. Unresolved
- Exact Content Security Policy (set at deployment, Phase 8).
- **Decimals:** the API and database do not yet state a two-decimal limit for `income_total`, `loan_amount` and `loan_annuity`, and the database column scale is unspecified. `API_DESIGN.md` and `DATABASE_DESIGN.md` are **not changed here**; they need a matching rule.
- Whether non-amount numbers (ratios, implied term) also show at most two decimals (proposal: yes).
- Session-expiry warning (LATER).
