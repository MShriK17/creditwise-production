# CreditWise Production Loan Underwriting Platform

Deployment-ready, real-time ML loan approval platform for **SecureTrust Bank**.
Combines leak-free, calibrated ML underwriting, deterministic banking policy guardrails, SHAP explainability, multi-dataset schema harmonization, PostgreSQL audit persistence, JWT/API-key RBAC, PSI/KS/Chi-square drift monitoring, a Next.js + Tailwind CSS fintech dashboard, and Docker + GitHub Actions CI/CD.

## Key Capabilities
- **Multi-Dataset Ingestion & Harmonization (`src/data/`)**: Normalizes heterogeneous loan CSV/Parquet schemas via [sources.yaml](data/sources.yaml), enforces canonical contracts, drops null targets (never imputes `Loan_Approved`), and emits leak-free training drift baselines.
- **Leak-Free Calibrated ML (`src/train.py`, `src/features.py`)**: 5-fold Stratified CV benchmarking (`LogisticRegression`, `RandomForest`, `HistGradientBoosting`, `LightGBM`, `XGBoost`), isotonic probability calibration, cost-tuned 3-tier thresholds (`AUTO_APPROVE`, `MANUAL_REVIEW`, `AUTO_REJECT`), and post-hoc fairness parity audits excluding `Gender` and `Marital_Status` from `X`.
- **Production FastAPI Backend (`api/`)**: SQLAlchemy 2.0 + Alembic migrations supporting PostgreSQL (with SQLite fallback for local/test), JWT + `X-API-Key` RBAC (`underwriter`, `senior_officer`, `admin`, `service`), SlowAPI rate limiting, senior officer manual review overrides, and live drift evaluation (`/v1/drift/evaluate`).
- **Next.js + Tailwind Fintech Dashboard (`frontend/`)**: Real-time Underwriting Workbench with SHAP attribution chart and banking ratios, Manual Review Queue, Batch CSV Scoring, and Model Governance / Fairness & Drift Monitoring.
- **Docker & CI/CD**: Multi-stage API & Next.js Dockerfiles, `docker-compose.yml` (`postgres`, `redis`, `api`, `frontend`), `.github/workflows/ci.yml`, `.github/workflows/cd.yml`, and [Cloud Run service manifest](deploy/cloudrun/service.yaml).

## Quickstart (Local Development)

### 1. Backend & ML Pipeline
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Harmonize datasets and train/calibrate model bundle + drift baseline
python -m src.data.harmonize
python -m src.train

# Run automated tests & static checks
pytest -v
ruff check src api tests
mypy src api

# Launch FastAPI server (http://localhost:8000/docs)
uvicorn api.main:app --reload --port 8000
```

Local dev seed accounts (when `CREDITWISE_ENV=development`):
- `admin@securetrust.bank` / `Admin123!` (`admin`)
- `officer@securetrust.bank` / `Officer123!` (`senior_officer`)
- `underwriter@securetrust.bank` / `Underwriter123!` (`underwriter`)

### 2. Next.js Fintech Dashboard
```bash
cd frontend
npm install
npm run dev   # http://localhost:3000
```

## Quickstart (Docker Compose)
Copy `.env.example` to `.env`, set strong secrets for production, and run:
```bash
docker compose up --build
```
- Next.js Fintech Dashboard: `http://localhost:3000`
- FastAPI Swagger UI: `http://localhost:8000/docs`
- Legacy Streamlit UI (optional): `docker compose --profile legacy up --build`

## Cloud Deployment (Neon + Render + Vercel)
1. **Neon PostgreSQL**: Create a Neon database and copy its connection string (`postgres://...sslmode=require`). `api/db.py` automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://`.
2. **Render (FastAPI Docker)**: Connect this repo (uses [render.yaml](render.yaml) & [Dockerfile](Dockerfile)). Set `DATABASE_URL` (Neon URL), `JWT_SECRET_KEY`, `CORS_ORIGINS=https://<your-vercel-domain>.vercel.app`, `CREDITWISE_ENV=production`, `CREDITWISE_SEED_DEV_USERS=false`.
3. **Vercel (Next.js)**: Set Root Directory to `frontend`, `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com`, and `NEXT_PUBLIC_DEMO_MODE=false`.
