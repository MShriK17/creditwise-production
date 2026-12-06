# CreditWise Loan System — Agent Engineering Contract

This repository is the production-ready, real-time ML loan underwriting system for **SecureTrust Bank**.
It is structured for autonomous and collaborative development in **Google Antigravity** (and compatible AI coding agents).

## Architecture Overview
- `src/config.py`: Central feature schema, protected attributes, 3-tier decision thresholds, and policy limits.
- `src/features.py`: Domain banking feature engineering (Total Income, LTI, LTV, EMI-to-Income, Savings Coverage).
- `src/train.py`: Leak-free `ColumnTransformer` + `Pipeline` training, 5-fold Stratified CV, probability calibration, cost-based threshold optimization, and fairness audit.
- `src/explain.py`: SHAP / model-based feature attribution mapped to human-readable underwriting reason codes.
- `api/schemas.py`: Strict Pydantic v2 request/response contracts.
- `api/rules.py`: Deterministic bank policy guardrails evaluated alongside ML predictions.
- `api/audit.py`: SQLite prediction and audit trail logger (`logs/predictions.db`).
- `api/main.py`: Real-time FastAPI inference server (`/health`, `/v1/predict`, `/v1/batch-predict`, `/v1/audit/recent`).
- `ui/app.py`: Streamlit loan officer dashboard consuming the FastAPI service.
- `tests/`: Automated unit and API integration tests.

## Non-Negotiable Engineering & ML Guardrails
1. **Never impute target labels**: Always drop rows where `Loan_Approved` is null before splitting or training.
2. **Zero data leakage**: Fit all imputers, scalers, and encoders strictly inside an `sklearn` `Pipeline` / `ColumnTransformer` on training folds only.
3. **Fairness by design**: Never pass `Gender` or `Marital_Status` into the model feature matrix `X`. Keep them solely for post-hoc fairness auditing.
4. **3-tier decisioning**: Always return `AUTO_APPROVE`, `MANUAL_REVIEW`, or `AUTO_REJECT` along with calibrated approval probability, policy flags, and top reason factors.
5. **Verify before finishing**: Run `pytest -v` (or `python -m unittest discover -s tests -v`) after any code change.

## Standard Commands
```bash
# 1. Install dependencies
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Train, calibrate, audit, and export the production model bundle
python -m src.train

# 3. Run automated tests
pytest -v

# 4. Start the real-time FastAPI inference service
uvicorn api.main:app --reload --port 8000

# 5. Start the Streamlit loan officer dashboard
streamlit run ui/app.py
```

## Suggested Backlog for Antigravity Agents
- Replace SQLite audit logging in `api/audit.py` with PostgreSQL + SQLAlchemy + Alembic migrations.
- Add MLflow experiment tracking and model registry promotion stages (`Staging` -> `Production`).
- Add an Evidently AI scheduled drift report comparing `logs/predictions.db` against `data/loan_approval_data.csv`.
- Add JWT / API-key authentication middleware and rate limiting to `api/main.py`.
- Add GitHub Actions CI running `ruff`, `mypy`, `pytest`, and Docker image builds.
