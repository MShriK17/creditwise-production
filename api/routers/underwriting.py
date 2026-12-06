"""Real-time single, smart batch CSV, and counterfactual underwriting routes."""

from __future__ import annotations

import csv
import io
import json
import time
import uuid

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from api.auth import Actor, require_roles
from api.db import get_db
from api.models import PredictionAudit
from api.registry import fast_predict_single_proba, registry
from api.rules import evaluate_policy_rules, route_decision
from api.schemas import (
    BatchLoanApplicationItem,
    BatchLoanRequest,
    BatchLoanResponse,
    CounterfactualResponse,
    EngineeredRatios,
    LoanApplicationRequest,
    LoanDecisionResponse,
    ReasonFactor,
    RowValidationError,
    SmartBatchResponse,
)
from src.config import AUTO_APPROVE_THRESHOLD, MANUAL_REVIEW_THRESHOLD
from src.counterfactual import generate_counterfactual
from src.explain import explain_single_prediction
from src.features import add_banking_features

router = APIRouter(prefix="/v1", tags=["underwriting"])

STRIPPED_EXTRA_COLUMNS = {"Applicant_ID", "Gender", "Marital_Status", "Loan_Approved", "Source_Dataset"}
MAX_VALIDATION_ERRORS = 5
CORE_MANDATORY_FIELDS = {"Applicant_Income", "Loan_Amount", "Credit_Score", "DTI_Ratio"}


def _score_single(
    application: LoanApplicationRequest | BatchLoanApplicationItem,
    actor: Actor,
    db: Session,
) -> LoanDecisionResponse:
    if registry.bundle is None:
        raise HTTPException(
            status_code=503,
            detail="Model artifact not loaded. Run `python -m src.train` to generate artifacts/model_bundle.joblib.",
        )

    t0 = time.perf_counter()
    payload = application.model_dump()
    imputed_fields = [k for k, v in payload.items() if v is None]
    raw_df = pd.DataFrame([payload])
    enriched_df = add_banking_features(raw_df)
    row = enriched_df.iloc[0]
    estimated_emi = round(float(row["Estimated_Monthly_EMI"]), 2)
    ratios = EngineeredRatios(
        total_income=round(float(row["Total_Income"]), 2),
        loan_to_income=round(float(row["Loan_to_Income"]), 4),
        loan_to_collateral=round(float(row["Loan_to_Collateral"]), 4),
        emi_to_income=round(float(row["EMI_to_Income"]), 4),
        savings_to_loan=round(float(row["Savings_to_Loan"]), 4),
        income_per_dependent=round(float(row["Income_per_Dependent"]), 2),
    )

    policy_flags, hard_reject = evaluate_policy_rules(application)
    model_pipe = registry.bundle["calibrated_pipeline"]
    approval_prob = fast_predict_single_proba(model_pipe, enriched_df, raw_df)

    auto_thresh = float(registry.bundle.get("auto_approve_threshold", AUTO_APPROVE_THRESHOLD))
    review_thresh = float(registry.bundle.get("manual_review_threshold", MANUAL_REVIEW_THRESHOLD))
    decision, risk_band = route_decision(
        approval_prob=approval_prob,
        auto_approve_threshold=auto_thresh,
        manual_review_threshold=review_thresh,
        policy_flags=policy_flags,
        hard_reject=hard_reject,
    )

    reasons_raw = explain_single_prediction(
        registry.bundle,
        raw_df,
        top_k=3,
        cached_explainer=registry.tree_explainer,
        X_feat=enriched_df,
    )
    reasons = [ReasonFactor(**r) for r in reasons_raw]
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    application_id = f"CW-{uuid.uuid4().hex[:10].upper()}"
    model_version = str(registry.bundle.get("model_version", "unknown"))

    audit_record = PredictionAudit(
        application_id=application_id,
        decision=decision,
        approval_probability=round(approval_prob, 4),
        risk_band=risk_band,
        estimated_monthly_emi=estimated_emi,
        model_version=model_version,
        latency_ms=latency_ms,
        actor_email=actor.email,
        policy_flags_json=json.dumps(policy_flags),
        top_reasons_json=json.dumps(reasons_raw),
        payload_json=json.dumps(payload),
    )
    db.add(audit_record)
    db.commit()

    return LoanDecisionResponse(
        application_id=application_id,
        decision=decision,
        approval_probability=round(approval_prob, 4),
        risk_band=risk_band,
        estimated_monthly_emi=estimated_emi,
        ratios=ratios,
        policy_flags=policy_flags,
        top_reasons=reasons,
        imputed_fields=imputed_fields,
        model_version=model_version,
        latency_ms=latency_ms,
    )


@router.post("/predict", response_model=LoanDecisionResponse)
def predict_loan(
    request: Request,
    application: LoanApplicationRequest,
    actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin", "service")),
    db: Session = Depends(get_db),
) -> LoanDecisionResponse:
    _ = request
    return _score_single(application, actor, db)


@router.post("/batch-predict", response_model=BatchLoanResponse)
def batch_predict_loans(
    request: Request,
    batch: BatchLoanRequest,
    actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin", "service")),
    db: Session = Depends(get_db),
) -> BatchLoanResponse:
    _ = request
    if not batch.impute_missing:
        for idx, item in enumerate(batch.applications):
            missing = [k for k, v in item.model_dump().items() if v is None]
            if missing:
                raise HTTPException(
                    status_code=422,
                    detail=f"Row {idx + 1} missing required fields with impute_missing=false: {', '.join(missing)}",
                )
    decisions = [_score_single(item, actor, db) for item in batch.applications]
    return BatchLoanResponse(count=len(decisions), decisions=decisions)


@router.post("/batch-predict/csv", response_model=SmartBatchResponse)
async def batch_predict_csv(
    file: UploadFile = File(...),
    impute_missing: bool = Query(default=True),
    actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin", "service")),
    db: Session = Depends(get_db),
) -> SmartBatchResponse:
    """Smart CSV ingestion endpoint: strips protected/extra columns, optionally imputes non-core fields, and caps errors."""
    if registry.bundle is None:
        raise HTTPException(
            status_code=503,
            detail="Model artifact not loaded. Run `python -m src.train` to generate artifacts/model_bundle.joblib.",
        )

    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV file must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is empty or missing header row.")

    stripped_lookup = {col.lower(): col for col in STRIPPED_EXTRA_COLUMNS}
    stripped_columns = [h for h in reader.fieldnames if h.strip().lower() in stripped_lookup]
    stripped_keys = set(stripped_columns)

    decisions: list[LoanDecisionResponse] = []
    validation_errors: list[RowValidationError] = []
    total_rows = 0
    skipped_count = 0

    row_model = BatchLoanApplicationItem if impute_missing else LoanApplicationRequest

    for idx, raw_row in enumerate(reader, start=2):
        total_rows += 1
        cleaned: dict[str, str | None] = {}
        for k, v in raw_row.items():
            if k is None:
                continue
            key = k.strip()
            if key in stripped_keys:
                continue
            val = v.strip() if isinstance(v, str) else v
            if impute_missing and key not in CORE_MANDATORY_FIELDS and (val is None or val == ""):
                cleaned[key] = None
            else:
                cleaned[key] = val
        try:
            app_req = row_model.model_validate(cleaned)
            decisions.append(_score_single(app_req, actor, db))
        except ValidationError as exc:
            skipped_count += 1
            if len(validation_errors) < MAX_VALIDATION_ERRORS:
                err_msg = "; ".join(
                    f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                    for err in exc.errors()[:2]
                )
                validation_errors.append(RowValidationError(row_number=idx, reason=err_msg))

    return SmartBatchResponse(
        total_rows=total_rows,
        processed_count=len(decisions),
        skipped_count=skipped_count,
        stripped_columns=stripped_columns,
        validation_errors=validation_errors,
        decisions=decisions,
    )


@router.post("/counterfactual", response_model=CounterfactualResponse)
def counterfactual_path(
    application: LoanApplicationRequest,
    _actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin", "service")),
) -> CounterfactualResponse:
    """Compute minimal actionable changes flipping MANUAL_REVIEW/AUTO_REJECT toward approval."""
    if registry.bundle is None:
        raise HTTPException(
            status_code=503,
            detail="Model artifact not loaded. Run `python -m src.train` to generate artifacts/model_bundle.joblib.",
        )
    result = generate_counterfactual(registry.bundle, application)
    return CounterfactualResponse(**result)
