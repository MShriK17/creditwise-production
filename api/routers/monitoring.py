"""Drift evaluation and portfolio/fairness metrics routes."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import Actor, require_roles
from api.db import get_db
from api.models import DriftReport, ManualReviewDecision, PredictionAudit
from api.schemas import DriftReportResponse, MetricsOverviewResponse
from src.config import METRICS_PATH, REFERENCE_PROFILE_PATH
from src.monitoring.drift import evaluate_drift

router = APIRouter(prefix="/v1", tags=["monitoring"])


@router.get("/metrics/overview", response_model=MetricsOverviewResponse)
def metrics_overview(
    _actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin")),
    db: Session = Depends(get_db),
) -> MetricsOverviewResponse:
    total = int(db.scalar(select(func.count(PredictionAudit.id))) or 0)
    override_count = int(db.scalar(select(func.count(ManualReviewDecision.id))) or 0)
    avg_latency = float(db.scalar(select(func.avg(PredictionAudit.latency_ms))) or 0.0)
    avg_prob = float(db.scalar(select(func.avg(PredictionAudit.approval_probability))) or 0.0)

    breakdown_rows = db.execute(
        select(PredictionAudit.decision, func.count(PredictionAudit.id)).group_by(PredictionAudit.decision)
    ).all()
    breakdown = {str(dec): int(cnt) for dec, cnt in breakdown_rows}

    training_metrics: dict[str, Any] | None = None
    if METRICS_PATH.exists():
        training_metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))

    return MetricsOverviewResponse(
        total_predictions=total,
        decision_breakdown=breakdown,
        override_count=override_count,
        avg_latency_ms=round(avg_latency, 2),
        avg_approval_probability=round(avg_prob, 4),
        training_metrics=training_metrics,
    )


@router.get("/drift/latest", response_model=DriftReportResponse | None)
def latest_drift_report(
    _actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin")),
    db: Session = Depends(get_db),
) -> DriftReportResponse | None:
    latest = db.scalar(select(DriftReport).order_by(DriftReport.id.desc()).limit(1))
    if latest is None:
        return None
    payload = json.loads(latest.report_json)
    return DriftReportResponse(**payload)


@router.post("/drift/evaluate", response_model=DriftReportResponse)
def run_drift_evaluation(
    window_size: int = Query(default=200, ge=5, le=5000),
    _actor: Actor = Depends(require_roles("senior_officer", "admin")),
    db: Session = Depends(get_db),
) -> DriftReportResponse:
    if not REFERENCE_PROFILE_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail="Reference drift profile missing. Run `python -m src.train` first.",
        )

    rows = db.scalars(
        select(PredictionAudit).order_by(PredictionAudit.id.desc()).limit(window_size)
    ).all()
    if not rows:
        summary = evaluate_drift(pd.DataFrame(), save_html=False)
        return DriftReportResponse(**summary)

    payloads = [json.loads(r.payload_json) for r in rows]
    probs = np.array([r.approval_probability for r in rows], dtype=float)
    current_df = pd.DataFrame(payloads)
    summary = evaluate_drift(current_df, current_probs=probs, save_html=True)

    record = DriftReport(
        sample_count=summary["sample_count"],
        reference_sample_count=summary["reference_sample_count"],
        overall_drift_detected=summary["overall_drift_detected"],
        drifted_features_count=summary["drifted_features_count"],
        prediction_psi=summary["prediction_psi"],
        report_json=json.dumps(summary),
        html_report_path=summary.get("html_report_path"),
    )
    db.add(record)
    db.commit()

    return DriftReportResponse(**summary)
