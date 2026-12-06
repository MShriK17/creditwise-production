"""Deterministic banking policy guardrails evaluated alongside ML predictions."""

from __future__ import annotations

from typing import Literal

from api.schemas import BatchLoanApplicationItem, LoanApplicationRequest
from src.config import (
    HARD_MAX_DTI_RATIO,
    HARD_MIN_CREDIT_SCORE,
    MAX_APPLICANT_AGE,
    MIN_APPLICANT_AGE,
)


def evaluate_policy_rules(app: LoanApplicationRequest | BatchLoanApplicationItem) -> tuple[list[str], bool]:
    """Return (policy_flags, hard_reject) based on SecureTrust Bank underwriting rules."""
    flags: list[str] = []
    hard_reject = False

    if app.Age is not None and (app.Age < MIN_APPLICANT_AGE or app.Age > MAX_APPLICANT_AGE):
        flags.append(f"Age {app.Age} outside eligible lending window ({MIN_APPLICANT_AGE}-{MAX_APPLICANT_AGE}).")
        hard_reject = True

    if app.Credit_Score < HARD_MIN_CREDIT_SCORE:
        flags.append(f"Credit score {app.Credit_Score:.0f} below minimum policy floor ({HARD_MIN_CREDIT_SCORE}).")
        hard_reject = True

    if app.DTI_Ratio > HARD_MAX_DTI_RATIO:
        flags.append(f"DTI ratio {app.DTI_Ratio:.2f} exceeds maximum policy cap ({HARD_MAX_DTI_RATIO:.2f}).")
        hard_reject = True

    coapp_inc = float(app.Coapplicant_Income or 0.0)
    collateral = float(app.Collateral_Value or 0.0)
    total_income = float(app.Applicant_Income) + coapp_inc
    if app.Employment_Status == "Unemployed" and coapp_inc <= 0 and collateral < app.Loan_Amount:
        flags.append("Unemployed applicant without co-applicant income or full collateral coverage.")
        hard_reject = True

    if total_income <= 0:
        flags.append("Zero declared household income requires manual verification.")
        hard_reject = True

    return flags, hard_reject


def route_decision(
    approval_prob: float,
    auto_approve_threshold: float,
    manual_review_threshold: float,
    policy_flags: list[str],
    hard_reject: bool,
) -> tuple[Literal["AUTO_APPROVE", "MANUAL_REVIEW", "AUTO_REJECT"], Literal["LOW", "MEDIUM", "HIGH"]]:
    """Combine calibrated probability and policy guardrails into a 3-tier decision."""
    if hard_reject:
        return "AUTO_REJECT", "HIGH"

    if approval_prob >= auto_approve_threshold and not policy_flags:
        return "AUTO_APPROVE", "LOW"

    if approval_prob >= manual_review_threshold:
        return "MANUAL_REVIEW", "MEDIUM"

    return "AUTO_REJECT", "HIGH"
