"""Audit trail query and senior officer manual-review override routes."""

from __future__ import annotations

import json
import math
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from api.auth import Actor, require_roles
from api.db import get_db
from api.models import ManualReviewDecision, PredictionAudit
from api.schemas import (
    AuditRecordOut,
    ManualOverrideInfo,
    ManualOverrideRequest,
    ManualOverrideResponse,
    PaginatedAuditResponse,
    ReasonFactor,
)

router = APIRouter(prefix="/v1", tags=["audit"])


def _serialize_audit_row(row: PredictionAudit) -> AuditRecordOut:
    override_info: ManualOverrideInfo | None = None
    if row.override is not None:
        override_info = ManualOverrideInfo(
            override_decision=row.override.override_decision,  # type: ignore[arg-type]
            rationale=row.override.rationale,
            reviewer_email=row.override.reviewer_email,
            reviewed_at=row.override.reviewed_at.isoformat(),
        )
    reasons_raw = json.loads(row.top_reasons_json) if row.top_reasons_json else []
    return AuditRecordOut(
        created_at=row.created_at.isoformat(),
        application_id=row.application_id,
        decision=row.decision,
        approval_probability=row.approval_probability,
        risk_band=row.risk_band,
        estimated_monthly_emi=row.estimated_monthly_emi,
        model_version=row.model_version,
        latency_ms=row.latency_ms,
        actor_email=row.actor_email,
        policy_flags=json.loads(row.policy_flags_json),
        top_reasons=[ReasonFactor(**item) for item in reasons_raw],
        payload=json.loads(row.payload_json),
        override=override_info,
    )


@router.get("/audit/recent")
def recent_audit_logs(
    limit: int = Query(default=20, ge=1, le=100),
    _actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin", "service")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PredictionAudit).order_by(PredictionAudit.id.desc()).limit(limit)
    ).all()
    return [
        {
            "created_at": r.created_at.isoformat(),
            "application_id": r.application_id,
            "decision": r.decision,
            "approval_probability": r.approval_probability,
            "risk_band": r.risk_band,
            "model_version": r.model_version,
            "latency_ms": r.latency_ms,
        }
        for r in rows
    ]


@router.get("/audit", response_model=PaginatedAuditResponse)
def list_audit_records(
    decision: str | None = Query(default=None),
    risk_band: str | None = Query(default=None),
    pending_override_only: bool = Query(default=False),
    search: str | None = Query(default=None, description="Filter by Application ID substring"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    limit: int | None = Query(default=None, ge=1, le=100),
    offset: int | None = Query(default=None, ge=0),
    _actor: Actor = Depends(require_roles("underwriter", "senior_officer", "admin")),
    db: Session = Depends(get_db),
) -> PaginatedAuditResponse:
    effective_limit = limit if limit is not None else page_size
    effective_offset = offset if offset is not None else (page - 1) * effective_limit
    effective_page = (effective_offset // effective_limit) + 1

    stmt = select(PredictionAudit).options(joinedload(PredictionAudit.override))
    count_stmt = select(func.count(PredictionAudit.id))

    if decision:
        stmt = stmt.where(PredictionAudit.decision == decision)
        count_stmt = count_stmt.where(PredictionAudit.decision == decision)
    if risk_band:
        stmt = stmt.where(PredictionAudit.risk_band == risk_band)
        count_stmt = count_stmt.where(PredictionAudit.risk_band == risk_band)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(PredictionAudit.application_id.ilike(pattern))
        count_stmt = count_stmt.where(PredictionAudit.application_id.ilike(pattern))
    if pending_override_only:
        stmt = stmt.outerjoin(ManualReviewDecision).where(ManualReviewDecision.id.is_(None))
        count_stmt = count_stmt.outerjoin(ManualReviewDecision).where(ManualReviewDecision.id.is_(None))

    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / effective_limit)) if total > 0 else 1
    rows = db.scalars(
        stmt.order_by(PredictionAudit.id.desc()).offset(effective_offset).limit(effective_limit)
    ).all()
    return PaginatedAuditResponse(
        total=total,
        page=effective_page,
        page_size=effective_limit,
        total_pages=total_pages,
        limit=effective_limit,
        offset=effective_offset,
        items=[_serialize_audit_row(r) for r in rows],
    )


@router.post("/applications/{application_id}/override", response_model=ManualOverrideResponse)
def override_application_decision(
    application_id: str,
    body: ManualOverrideRequest,
    actor: Actor = Depends(require_roles("senior_officer", "admin")),
    db: Session = Depends(get_db),
) -> ManualOverrideResponse:
    audit_row = db.scalar(
        select(PredictionAudit)
        .options(joinedload(PredictionAudit.override))
        .where(PredictionAudit.application_id == application_id)
    )
    if audit_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application '{application_id}' not found.",
        )

    if audit_row.override is not None:
        audit_row.override.override_decision = body.override_decision
        audit_row.override.rationale = body.rationale
        audit_row.override.reviewer_id = actor.user_id
        audit_row.override.reviewer_email = actor.email
        override_row = audit_row.override
    else:
        override_row = ManualReviewDecision(
            application_id=application_id,
            reviewer_id=actor.user_id,
            reviewer_email=actor.email,
            override_decision=body.override_decision,
            rationale=body.rationale,
        )
        db.add(override_row)

    db.commit()
    db.refresh(override_row)

    return ManualOverrideResponse(
        application_id=application_id,
        original_decision=audit_row.decision,
        override_decision=override_row.override_decision,  # type: ignore[arg-type]
        rationale=override_row.rationale,
        reviewer_email=override_row.reviewer_email,
        reviewed_at=override_row.reviewed_at.isoformat(),
    )
