"""Strict Pydantic v2 schemas for real-time CreditWise loan underwriting."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoanApplicationRequest(BaseModel):
    """Incoming real-time loan application payload."""

    model_config = ConfigDict(extra="forbid")

    Applicant_Income: float = Field(..., ge=0, description="Monthly income of primary applicant")
    Coapplicant_Income: float = Field(0.0, ge=0, description="Monthly income of co-applicant")
    Employment_Status: Literal["Salaried", "Self-employed", "Contract", "Unemployed"]
    Age: int = Field(..., ge=18, le=80)
    Dependents: int = Field(0, ge=0, le=10)
    Credit_Score: float = Field(..., ge=300, le=900)
    Existing_Loans: int = Field(0, ge=0, le=20)
    DTI_Ratio: float = Field(..., ge=0.0, le=1.5, description="Debt-to-Income ratio (e.g. 0.35)")
    Savings: float = Field(0.0, ge=0)
    Collateral_Value: float = Field(0.0, ge=0)
    Loan_Amount: float = Field(..., gt=0)
    Loan_Term: int = Field(..., ge=6, le=360, description="Loan duration in months")
    Loan_Purpose: Literal["Personal", "Car", "Business", "Home", "Education"]
    Property_Area: Literal["Urban", "Semiurban", "Rural"]
    Education_Level: Literal["Graduate", "Not Graduate"]
    Employer_Category: Literal["Private", "Government", "Unemployed", "MNC", "Business"]


class ReasonFactor(BaseModel):
    feature: str
    direction: Literal["positive", "negative"]
    impact: float
    reason: str


class EngineeredRatios(BaseModel):
    total_income: float
    loan_to_income: float
    loan_to_collateral: float
    emi_to_income: float
    savings_to_loan: float
    income_per_dependent: float


class BatchLoanApplicationItem(BaseModel):
    """Batch loan application item allowing None on non-mandatory fields when impute_missing=True."""

    model_config = ConfigDict(extra="forbid")

    Applicant_Income: float = Field(..., ge=0, description="Monthly income of primary applicant")
    Coapplicant_Income: float | None = Field(default=None, ge=0, description="Monthly income of co-applicant")
    Employment_Status: Literal["Salaried", "Self-employed", "Contract", "Unemployed"] | None = None
    Age: int | None = Field(default=None, ge=18, le=80)
    Dependents: int | None = Field(default=None, ge=0, le=10)
    Credit_Score: float = Field(..., ge=300, le=900)
    Existing_Loans: int | None = Field(default=None, ge=0, le=20)
    DTI_Ratio: float = Field(..., ge=0.0, le=1.5, description="Debt-to-Income ratio (e.g. 0.35)")
    Savings: float | None = Field(default=None, ge=0)
    Collateral_Value: float | None = Field(default=None, ge=0)
    Loan_Amount: float = Field(..., gt=0)
    Loan_Term: int | None = Field(default=None, ge=6, le=360, description="Loan duration in months")
    Loan_Purpose: Literal["Personal", "Car", "Business", "Home", "Education"] | None = None
    Property_Area: Literal["Urban", "Semiurban", "Rural"] | None = None
    Education_Level: Literal["Graduate", "Not Graduate"] | None = None
    Employer_Category: Literal["Private", "Government", "Unemployed", "MNC", "Business"] | None = None


class LoanDecisionResponse(BaseModel):
    application_id: str
    decision: Literal["AUTO_APPROVE", "MANUAL_REVIEW", "AUTO_REJECT"]
    approval_probability: float = Field(..., ge=0.0, le=1.0)
    risk_band: Literal["LOW", "MEDIUM", "HIGH"]
    estimated_monthly_emi: float
    ratios: EngineeredRatios | None = None
    policy_flags: list[str]
    top_reasons: list[ReasonFactor]
    imputed_fields: list[str] = Field(default_factory=list)
    model_version: str
    latency_ms: float


class BatchLoanRequest(BaseModel):
    applications: list[BatchLoanApplicationItem] = Field(..., min_length=1, max_length=250)
    impute_missing: bool = True


class BatchLoanResponse(BaseModel):
    count: int
    decisions: list[LoanDecisionResponse]


class RowValidationError(BaseModel):
    row_number: int
    reason: str


class SmartBatchResponse(BaseModel):
    total_rows: int
    processed_count: int
    skipped_count: int
    stripped_columns: list[str]
    validation_errors: list[RowValidationError]
    decisions: list[LoanDecisionResponse]


class CounterfactualChange(BaseModel):
    feature: str
    label: str
    current_value: float | int
    suggested_value: float | int
    delta_display: str
    rationale: str


class CounterfactualResponse(BaseModel):
    already_approved: bool
    achievable: bool
    current_decision: Literal["AUTO_APPROVE", "MANUAL_REVIEW", "AUTO_REJECT"]
    current_probability: float = Field(..., ge=0.0, le=1.0)
    target_threshold: float = Field(..., ge=0.0, le=1.0)
    projected_decision: Literal["AUTO_APPROVE", "MANUAL_REVIEW", "AUTO_REJECT"]
    projected_probability: float = Field(..., ge=0.0, le=1.0)
    projected_emi: float
    changes: list[CounterfactualChange]


class AdminUserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: str


class AdminUserCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["underwriter", "senior_officer", "admin", "service"] = "underwriter"


class AdminUserUpdateRequest(BaseModel):
    role: Literal["underwriter", "senior_officer", "admin", "service"] | None = None
    is_active: bool | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    model_loaded: bool
    database_connected: bool
    model_version: str


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class UserProfile(BaseModel):
    id: int | None
    email: str
    full_name: str
    role: str
    auth_type: str = "jwt"


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserProfile


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    role: Literal["service", "underwriter", "senior_officer"] = "service"


class ApiKeyCreateResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    api_key: str
    role: str
    created_at: str


class ManualOverrideInfo(BaseModel):
    override_decision: Literal["APPROVE", "REJECT"]
    rationale: str
    reviewer_email: str
    reviewed_at: str


class AuditRecordOut(BaseModel):
    created_at: str
    application_id: str
    decision: str
    approval_probability: float
    risk_band: str
    estimated_monthly_emi: float
    model_version: str
    latency_ms: float
    actor_email: str
    policy_flags: list[str]
    top_reasons: list[ReasonFactor]
    payload: dict[str, Any]
    override: ManualOverrideInfo | None = None


class PaginatedAuditResponse(BaseModel):
    total: int
    page: int = 1
    page_size: int = 25
    total_pages: int = 1
    limit: int
    offset: int
    items: list[AuditRecordOut]


class ManualOverrideRequest(BaseModel):
    override_decision: Literal["APPROVE", "REJECT"]
    rationale: str = Field(..., min_length=5, max_length=1000)


class ManualOverrideResponse(BaseModel):
    application_id: str
    original_decision: str
    override_decision: Literal["APPROVE", "REJECT"]
    rationale: str
    reviewer_email: str
    reviewed_at: str


class DriftFeatureStatus(BaseModel):
    feature: str
    kind: Literal["numeric", "categorical"]
    psi: float
    p_value: float
    reference_mean: float | None = None
    current_mean: float | None = None
    warning: bool
    drifted: bool


class DriftReportResponse(BaseModel):
    evaluated_at: str
    sample_count: int
    reference_sample_count: int
    overall_drift_detected: bool
    drifted_features_count: int
    prediction_psi: float | None = None
    features: list[DriftFeatureStatus]
    html_report_path: str | None = None


class MetricsOverviewResponse(BaseModel):
    total_predictions: int
    decision_breakdown: dict[str, int]
    override_count: int
    avg_latency_ms: float
    avg_approval_probability: float
    training_metrics: dict[str, Any] | None = None
