# CreditPulse – User Roles

**Status:** Phase 1 / Batch 1 – Draft for review

## 1. Why Two Roles
The MVP needs only one operational role and one supervisory role. Fewer roles means simpler, more testable access control. More roles are **LATER – NOT PART OF INITIAL MVP**.

*Alternative considered:* the original brief lists five roles (Loan Officer, Credit Risk Analyst, Risk Manager, Administrator, Data Scientist). Rejected for MVP because most of their distinct features (portfolio reports, model management) are LATER features.

## 2. Roles

### Credit Analyst
Primary day-to-day user. Assesses individual borrowers.
- Register, edit, list, search and view borrowers.
- Manage borrower financial information.
- Request credit risk predictions.
- View prediction results and history.
- View SHAP explanations.
- View the main dashboard.

### Admin
Includes **all Credit Analyst capabilities**, plus:
- Create, edit, deactivate user accounts; assign roles.
- Manage system-level settings (for example risk category thresholds).
- Review system activity (audit log).

## 3. Permission Matrix
| Capability | Credit Analyst | Admin |
|---|:-:|:-:|
| Log in / log out | ✔ | ✔ |
| Create / edit borrower | ✔ | ✔ |
| List / search / view borrower | ✔ | ✔ |
| Request prediction | ✔ | ✔ |
| View prediction history | ✔ | ✔ |
| View SHAP explanation | ✔ | ✔ |
| View main dashboard | ✔ | ✔ |
| Manage user accounts | ✘ | ✔ |
| Manage system settings | ✘ | ✔ |
| View audit / activity log | ✘ | ✔ |

*Unresolved:* whether borrower deletion exists in MVP, and who may do it (assumed: soft-deactivate only, Admin). Decide in Batch 3.

## 4. Access Control Approach
- Role is stored on the user record and embedded in the JWT.
- Every protected API endpoint checks the role on the server. Hiding buttons in the UI is a convenience only, never the security control.
- Unauthorized requests return 401 (not authenticated) or 403 (not permitted).
- Inactive users cannot log in.

## 5. Guardrails
- Admin accounts are created by an existing Admin (initial Admin seeded from environment configuration, not hard-coded credentials).
- An Admin should not be able to remove the last active Admin.
- Role changes and user management actions are audit-logged.

## 6. LATER Roles (documented only)
| Role | Likely added capability |
|---|---|
| Loan Officer | Application intake, read-only risk view |
| Risk Manager | Portfolio monitoring, model performance |
| Data Scientist | Dataset exploration, model training, versioning |

## 7. Assumptions
- **A1:** A user holds exactly one role.
- **A2:** All analysts can see all borrowers (no per-analyst data partitioning in MVP).
