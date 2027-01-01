# CreditPulse – User Roles

**Status:** Approved (Phase 1; amended in the Phase 2 review, 2027-01-02)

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
- Change own password; see the risk thresholds used on each prediction (there is no separate thresholds page for analysts).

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
| Change own password | ✔ | ✔ |
| View risk thresholds used on each prediction (no separate thresholds page) | ✔ | ✔ |
| Deactivate / reactivate borrower | ✘ | ✔ |

*Decided:* borrowers are never deleted; only an Admin can deactivate or reactivate a borrower.

## 4. Access Control Approach
- The role is stored on the user record in the database. The token identifies the user, but **the server reloads the user (role and active status) from the database on every request**, so a role change or deactivation applies immediately.
- Every protected API endpoint checks the role on the server. Hiding buttons in the UI is a convenience only, never the security control.
- Unauthorized requests return 401 (not authenticated) or 403 (not permitted).
- Inactive users cannot log in.

## 5. Guardrails
- The **first Admin is created by a one-time command-line script**, with the password entered at run time (never stored in code or configuration); the script refuses to run if an Admin already exists.
- All other accounts, including further Admins, are created by an existing Admin. There is no self-registration.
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
