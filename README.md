# CreditPulse

AI-powered credit risk assessment and decision-support platform for **individual consumer cash loans**.

> **Decision-support only:** CreditPulse estimates the probability of payment difficulties (Home Credit `TARGET` definition) and explains model contributions using SHAP. It never approves or rejects a loan, and SHAP values reflect model contribution, not causation.

---

## Project Status

- **Phase 1 – Requirements Analysis:** Complete (`docs/business/`)
- **Phase 2 – System Design & Architecture:** Complete (`docs/architecture/`, `docs/database/`, `docs/ml/`, `docs/api/`)
- **Phase 3 – Dataset Collection & EDA:** Complete (`docs/data/`, `docs/ml/PREPROCESSING_PLAN.md`, `ml/data/`, `ml/features/`)
- **Phase 4 – Machine Learning Development:** Complete (`ml/preprocessing/`, `ml/training/`, `ml/evaluation/`, `ml/explainability/`, `ml/inference/`, `docs/ml/MODEL_CARD.md`, `v1.0.0` Joblib artifact + SHA-256 in gitignored `ml/artifacts/v1.0.0/`, 41 passing tests)
- **Phases 5–8 (Backend, Frontend, QA, Deployment):** Not started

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
│   ├── ml/                     # ML architecture, preprocessing plan, evaluation reports & model card
│   ├── CHANGELOG.md
│   └── PROJECT_ROADMAP.md
├── ml/
│   ├── artifacts/              # Versioned Joblib bundles, metadata & SHA-256 (gitignored)
│   ├── data/                   # Read-only loader, cash-loan filter, stratified split, profiler
│   ├── evaluation/             # Validation calibration CV & threshold tables
│   ├── explainability/         # SHAP canonical 14-feature aggregation
│   ├── features/               # Shared stateless feature module (training + future API)
│   ├── inference/              # SHA-256 verified artifact loader & in-process SHAP predictor
│   ├── preprocessing/          # Training-only scikit-learn preprocessing pipeline
│   └── training/               # Baseline, CV model comparison & final release script
├── tests/
│   └── ml/                     # Loader, feature parity, preprocessing, calibration, SHAP & artifact tests
├── pytest.ini
├── requirements.txt            # Pinned Python 3.13 dependencies (Phase 4 scope)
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

### Run All Tests (Data, Features, Preprocessing, Calibration, SHAP, and Artifact Verification)

```powershell
python -m pytest -v
```

### Run Offline ML Pipeline Scripts

```powershell
# Read-only data profiling report (training-only TARGET exploration)
python -m ml.data.profile_data

# Baseline validation report (Dummy vs Logistic Regression)
python -m ml.training.baseline

# Model comparison & 3-fold training CV tuning
python -m ml.training.compare_models

# 5-fold validation calibration CV & threshold analysis
python -m ml.evaluation.calibration

# Final fit (train + val), one-time test evaluation, and versioned artifact build
python -m ml.training.release
```

---

## Key Design Constraints

- **No currency assumed:** Monetary values are in dataset units (never assumed to be INR).
- **Target fidelity:** `TARGET` keeps the exact Home Credit definition ("payment difficulties").
- **No data leakage:** All preprocessing parameters (medians, 99.5th percentile caps, rare-category groupings, scalers, encoders) are fitted on the training split only.
- **No real personal data in MVP:** Only fictional borrower names and public dataset training records are permitted.
