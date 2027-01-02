# CreditPulse

AI-powered credit risk assessment and decision-support platform for **individual consumer cash loans**.

> **Decision-support only:** CreditPulse estimates the probability of payment difficulties (Home Credit `TARGET` definition) and explains model contributions using SHAP. It never approves or rejects a loan, and SHAP values reflect model contribution, not causation.

---

## Project Status

- **Phase 1 – Requirements Analysis:** Complete (`docs/business/`)
- **Phase 2 – System Design & Architecture:** Complete (`docs/architecture/`, `docs/database/`, `docs/ml/`, `docs/api/`)
- **Phase 3 – Dataset Collection & EDA:** Complete (`docs/data/`, `docs/ml/PREPROCESSING_PLAN.md`, `ml/data/`, `ml/features/`, 22 passing tests)
- **Phases 4–8 (ML training, Backend, Frontend, QA, Deployment):** Not started

See [docs/PROJECT_ROADMAP.md](docs/PROJECT_ROADMAP.md) for the full lifecycle and batch plan.

---

## Repository Layout (Current)

```text
CreditPulse/
├── data/
│   └── raw/                    # Untracked raw Kaggle CSVs (read-only; gitignored)
├── docs/
│   ├── api/                    # API design
│   ├── architecture/           # System, stack, frontend, security, summary
│   ├── business/               # Overview, problem, requirements, roles
│   ├── data/                   # Dataset selection, data dictionary, data quality report
│   ├── database/               # Database design & ER diagram
│   ├── ml/                     # ML architecture & preprocessing plan
│   ├── CHANGELOG.md
│   └── PROJECT_ROADMAP.md
├── ml/
│   ├── data/                   # Read-only loader, cash-loan filter, stratified split, profiler
│   └── features/               # Shared stateless feature module (training + future API)
├── tests/
│   └── ml/                     # Filter, split, feature builder, and parity tests
├── pytest.ini
├── requirements.txt            # Pinned Python 3.13 dependencies (Phase 3 scope)
└── README.md
```

---

## Local Setup (Windows PowerShell)

### Prerequisites
- **Python 3.13** (verified on Python 3.13.5)
- Raw dataset files placed in `data/raw/` (not committed to Git):
  - `data/raw/application_train.csv`
  - `data/raw/HomeCredit_columns_description.csv`
  - Source: [Home Credit Default Risk (Kaggle)](https://www.kaggle.com/competitions/home-credit-default-risk/data)

### 1. Create and Activate the Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Pinned Dependencies

```powershell
pip install -r requirements.txt
```

---

## Commands

### Run All Tests (Filter, Split, Feature Builder, and Parity)

```powershell
python -m pytest -v
```

### Run the Read-Only Data Profiling Report

Prints the verified stratified 70/15/15 split counts, data quality checks, and training-only `TARGET` relationships without modifying `data/raw/`:

```powershell
python -m ml.data.profile_data
```

---

## Key Design Constraints

- **No currency assumed:** Monetary values are in dataset units (never assumed to be INR).
- **Target fidelity:** `TARGET` keeps the exact Home Credit definition ("payment difficulties").
- **No data leakage:** All preprocessing parameters (medians, 99.5th percentile caps, rare-category groupings, scalers, encoders) will be fitted on the training split only in Phase 4.
- **No real personal data in MVP:** Only fictional borrower names and public dataset training records are permitted.
