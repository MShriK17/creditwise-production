# CreditWise — Real-Time Loan Underwriting & ML Governance Platform

[Live App](https://www.google.com/search?q=https%3A%2F%2Fcreditwise-production.vercel.app)
[API Docs](https://www.google.com/search?q=https%3A%2F%2Fcreditwise-production.onrender.com%2Fdocs)
[Python](https://www.google.com/search?q=https%3A%2F%2Fwww.python.org%2F)
[Next.js](https://www.google.com/search?q=https%3A%2F%2Fnextjs.org%2F)
[PostgreSQL](https://www.google.com/search?q=https%3A%2F%2Fneon.com%2F)

**CreditWise** is a production-ready, real-time machine learning loan underwriting system built for **SecureTrust Bank**. It transforms a prototype Jupyter classification notebook into a full-stack fintech platform featuring Platt-calibrated **LightGBM** risk scoring, sub-35 ms cached **SHAP** explainability, a **Path-to-Approval** counterfactual simulator, deterministic banking policy guardrails, role-based **PostgreSQL** audit trails, and live **PSI / KS / Chi-Square** feature-drift governance.

## Live Deployment

- **Web Workbench (Vercel):** https://creditwise-production.vercel.app
- **FastAPI Swagger Docs (Render):** https://creditwise-production.onrender.com/docs
- **API Health Check:** https://creditwise-production.onrender.com/health

> **Note on Free-Tier Cold Starts:** The Render backend spins down after 15 minutes of inactivity. If the first request after a break takes ~30–50 seconds, wait for the health check to wake the container—subsequent inference calls run in ~31 ms.

## Key Engineering Highlights

| Metric / Capability | Verified Production Result |
| :--- | :--- |
| **Winning Model** | Platt-calibrated LightGBM (`v20261206102940`) |
| **Holdout Performance** | **0.9772** ROC-AUC &middot; **0.9170** PR-AUC &middot; **0.0353** Brier &middot; **0.0256** ECE |
| **Inference Latency** | **31.77 ms** avg (reduced from 842–4,023 ms via startup-cached `shap.TreeExplainer`) |
| **Fairness Governance** | Protected attributes excluded from training; automatic `< 0.80` Disparate Impact compliance alerts |
| **Drift Telemetry** | Live PSI, Kolmogorov-Smirnov, and Chi-Square checks vs. leak-free training reference profile |
| **Quality & CI/CD** | **21/21** `pytest` passing &middot; `ruff` (0 errors) &middot; `mypy` (28 files, 0 issues) &middot; **1m 28s** slim Docker build |

## System Architecture

```mermaid
flowchart LR
    UI["Next.js 15 Frontend (Vercel)"] -->|"HTTPS + JWT / RBAC"| API["FastAPI Service (Render Docker)"]
    API -->|"Cached In-Memory"| ML["LightGBM + SHAP + Policy Rules"]
    API -->|"SQLAlchemy 2.0 + Alembic"| DB[("Neon PostgreSQL")]
    DB -->|"Live Traffic vs. Reference"| DRIFT["PSI / KS / Chi-Square Drift Engine"]
    GH["GitHub Actions CI"] -.->|"ruff, mypy, pytest, docker-build"| API
```

## Prototype-to-Production Upgrades

1. **Eliminated Target Fabrication:** Dropped 50 rows with null `Loan_Approved` labels instead of imputing them as `"No"`, preserving 950 verified labeled records (`652 No`, `298 Yes`).
2. **Zero Train-Test Leakage:** Unified imputation, scaling, one-hot encoding, and 7 engineered banking ratios (`Total_Income`, `Loan_to_Income`, `Loan_to_Collateral`, `Estimated_Monthly_EMI`, `EMI_to_Income`, `Savings_to_Loan`, `Income_per_Dependent`) inside a scikit-learn `ColumnTransformer` + `Pipeline`.
3. **Fairness by Design:** Excluded `Applicant_ID`, `Gender`, and `Marital_Status` from model features while retaining them for post-hoc fairness parity auditing.
4. **Calibrated Three-Tier Routing:** Switched from isotonic calibration (which collapsed small-sample tails to `0%`/`100%`) to Platt scaling (`sigmoid`) and routed applicants into `AUTO_APPROVE`, `MANUAL_REVIEW`, or `AUTO_REJECT` alongside hard banking policy guardrails.
5. **Explainability & Actionable Guidance:** Cached `shap.TreeExplainer` returns top positive/negative decision drivers, while `POST /v1/counterfactual` computes minimal feasible changes to flip rejected or borderline cases.

## Model Benchmarks & Governance

### 5-Fold Stratified Cross-Validation

| Model | CV ROC-AUC | CV PR-AUC | CV F1 | Precision | Recall |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Logistic Regression | 0.9204 | 0.8405 | 0.7557 | 0.6929 | 0.8321 |
| Random Forest | 0.9887 | 0.9658 | 0.9308 | 0.9031 | 0.9624 |
| HistGradientBoosting | 0.9900 | 0.9734 | 0.9342 | 0.9162 | 0.9540 |
| **LightGBM (Winner)** | **0.9907** | **0.9752** | **0.9350** | **0.9062** | **0.9664** |
| XGBoost | 0.9907 | 0.9758 | 0.9345 | 0.9125 | 0.9581 |

### Post-Hoc Fairness Parity Audit (Holdout Set)

| Protected / Regional Group | Predicted Approval Breakdown | Max Disparity | Disparate Impact (DI) | Status |
| :--- | :--- | :---: | :---: | :---: |
| **Gender** | Female 31.0% &middot; Male 30.0% | 0.99% | 0.97 | Pass (`>= 0.80`) |
| **Marital Status** | Married 27.5% &middot; Single 33.3% | 5.81% | 0.83 | Pass (`>= 0.80`) |
| **Property Area** | Rural 32.7% &middot; Semiurban 24.2% &middot; Urban 32.2% | 8.49% | 0.74 | Alert (`< 0.80`) |

## Platform Workspaces & API Endpoints

### Next.js 15 Frontend (`frontend/`)
- **Underwrite Workbench:** Preset scenarios, calibrated approval probability gauge, engineered ratios, policy guardrail alerts, Recharts SHAP bar chart, Live What-If simulator, Path-to-Approval counterfactuals, `INR / USD` currency toggle, and 1-click **PDF Decision Memo** export.
- **Review Queue:** Searchable, paginated PostgreSQL audit trail with senior officer `APPROVE` / `REJECT` override governance.
- **Batch Scoring:** Smart CSV uploader that auto-strips protected/extra columns, optionally imputes blank cells via the trained pipeline, chunks large CSVs (200 rows/batch) with live progress, and exports scored CSVs.
- **Fairness & Drift:** Live KPI cards, CV benchmark comparison, 80%-rule fairness compliance alerts, and on-demand PSI/KS/Chi-Square drift telemetry.

### Core FastAPI Endpoints (`api/`)

| Endpoint | Auth | Purpose |
| :--- | :--- | :--- |
| `GET /health` | Public | Liveness probe returning model load status and version |
| `POST /v1/auth/login` & `/register` | Public | Bcrypt-verified JWT login and role-scoped registration |
| `POST /v1/predict` | JWT / API Key | Audited real-time scoring with SHAP drivers and policy flags |
| `POST /v1/simulate` | JWT / API Key | Non-audited real-time What-If simulation |
| `POST /v1/counterfactual` | JWT / API Key | Minimal feasible Path-to-Approval recommendations |
| `POST /v1/batch-predict` | JWT / API Key | Portfolio batch scoring with imputation support |
| `GET /v1/audit/*` & `POST /override` | RBAC | Paginated audit trail, senior officer overrides, PDF memo export |
| `GET /v1/monitoring/drift` | JWT / API Key | Live PSI / KS / Chi-Square drift check vs. reference baseline |

## Project Structure

```text
creditwise-production/
├── .agents/rules/           # Antigravity AI coding agent ML guardrails
├── .github/workflows/       # GitHub Actions CI (backend-qa, frontend-qa, docker-build) & manual CD
├── alembic/                 # PostgreSQL schema migrations (0001_initial_schema)
├── api/                     # FastAPI app, SQLAlchemy 2.0 models, JWT/RBAC auth, rules, routers
├── artifacts/               # Serialized model_bundle.joblib, metrics.json, reference_profile.json
├── data/                    # Raw dataset and harmonized Parquet outputs
├── frontend/                # Next.js 15 + TypeScript + Tailwind CSS + Recharts web portal
├── src/                     # Multi-dataset adapters, feature engineering, training, SHAP, drift
├── tests/                   # 21 automated unit, API, harmonization, and drift tests
├── Dockerfile               # Slim Python 3.12 production API container (libgomp1 + Alembic)
├── docker-compose.yml       # Local full-stack orchestration (Postgres, Redis, API, Frontend)
├── requirements-api.txt     # Lean runtime dependencies for fast cloud Docker builds
└── requirements.txt         # Full training, evaluation, and dev dependencies
```

## Local Quickstart

### 1. Backend & ML Pipeline
```bash
git clone https://github.com/MShriK17/creditwise-production.git
cd creditwise-production

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Harmonize data, train & calibrate model, and verify all 21 tests
python -m src.data.harmonize
python -m src.train
pytest -v

# Launch FastAPI server (http://localhost:8000/docs)
uvicorn api.main:app --reload --port 8000
```

### 2. Frontend Portal
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000/login` to access the workbench.

### 3. Docker Compose (Full Stack)
```bash
cp .env.example .env
docker compose up --build
```

## Cloud Environment Variables

| Service | Required Environment Variables |
| :--- | :--- |
| **Render (FastAPI)** | `DATABASE_URL` (Neon `postgresql://...?sslmode=require`), `JWT_SECRET_KEY`, `ENVIRONMENT=production`, `CORS_ORIGINS=https://creditwise-production.vercel.app,http://localhost:3000` |
| **Vercel (Next.js)** | `NEXT_PUBLIC_API_URL=https://creditwise-production.onrender.com`, `NEXT_PUBLIC_DEMO_MODE=true` |

## Author

**Mahesh Khumkar** — [GitHub (@MShriK17)](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FMShriK17)
