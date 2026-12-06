export const EMPLOYMENT_STATUS_OPTIONS = [
  "Salaried",
  "Self-employed",
  "Contract",
  "Unemployed",
] as const;

export const LOAN_PURPOSE_OPTIONS = [
  "Home",
  "Personal",
  "Car",
  "Business",
  "Education",
] as const;

export const PROPERTY_AREA_OPTIONS = ["Urban", "Semiurban", "Rural"] as const;

export const EDUCATION_LEVEL_OPTIONS = ["Graduate", "Not Graduate"] as const;

export const EMPLOYER_CATEGORY_OPTIONS = [
  "Private",
  "Government",
  "MNC",
  "Business",
  "Unemployed",
] as const;

export type DecisionTier = "AUTO_APPROVE" | "MANUAL_REVIEW" | "AUTO_REJECT";
export type RiskBand = "LOW" | "MEDIUM" | "HIGH";

export interface LoanApplicationPayload {
  Applicant_Income: number;
  Coapplicant_Income: number;
  Employment_Status: (typeof EMPLOYMENT_STATUS_OPTIONS)[number];
  Age: number;
  Dependents: number;
  Credit_Score: number;
  Existing_Loans: number;
  DTI_Ratio: number;
  Savings: number;
  Collateral_Value: number;
  Loan_Amount: number;
  Loan_Term: number;
  Loan_Purpose: (typeof LOAN_PURPOSE_OPTIONS)[number];
  Property_Area: (typeof PROPERTY_AREA_OPTIONS)[number];
  Education_Level: (typeof EDUCATION_LEVEL_OPTIONS)[number];
  Employer_Category: (typeof EMPLOYER_CATEGORY_OPTIONS)[number];
}

export interface ReasonFactor {
  feature: string;
  direction: "positive" | "negative";
  impact: number;
  reason: string;
}

export interface EngineeredRatios {
  total_income: number;
  loan_to_income: number;
  loan_to_collateral: number;
  emi_to_income: number;
  savings_to_loan: number;
  income_per_dependent: number;
}

export interface BatchLoanItemPayload {
  Applicant_Income: number;
  Coapplicant_Income: number | null;
  Employment_Status: (typeof EMPLOYMENT_STATUS_OPTIONS)[number] | null;
  Age: number | null;
  Dependents: number | null;
  Credit_Score: number;
  Existing_Loans: number | null;
  DTI_Ratio: number;
  Savings: number | null;
  Collateral_Value: number | null;
  Loan_Amount: number;
  Loan_Term: number | null;
  Loan_Purpose: (typeof LOAN_PURPOSE_OPTIONS)[number] | null;
  Property_Area: (typeof PROPERTY_AREA_OPTIONS)[number] | null;
  Education_Level: (typeof EDUCATION_LEVEL_OPTIONS)[number] | null;
  Employer_Category: (typeof EMPLOYER_CATEGORY_OPTIONS)[number] | null;
}

export interface LoanDecisionResponse {
  application_id: string;
  decision: DecisionTier;
  approval_probability: number;
  risk_band: RiskBand;
  estimated_monthly_emi: number;
  ratios: EngineeredRatios | null;
  policy_flags: string[];
  top_reasons: ReasonFactor[];
  imputed_fields?: string[];
  model_version: string;
  latency_ms: number;
}

export interface BatchLoanResponse {
  count: number;
  decisions: LoanDecisionResponse[];
}

export interface RowValidationError {
  row_number: number;
  reason: string;
}

export interface SmartBatchResponse {
  total_rows: number;
  processed_count: number;
  skipped_count: number;
  stripped_columns: string[];
  validation_errors: RowValidationError[];
  decisions: LoanDecisionResponse[];
}

export interface CounterfactualChange {
  feature: string;
  label: string;
  current_value: number;
  suggested_value: number;
  delta_display: string;
  rationale: string;
}

export interface CounterfactualResponse {
  already_approved: boolean;
  achievable: boolean;
  current_decision: DecisionTier;
  current_probability: number;
  target_threshold: number;
  projected_decision: DecisionTier;
  projected_probability: number;
  projected_emi: number;
  changes: CounterfactualChange[];
}

export interface AdminUserOut {
  id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  model_loaded: boolean;
  database_connected: boolean;
  model_version: string;
}

export interface UserProfile {
  id: number | null;
  email: string;
  full_name: string;
  role: string;
  auth_type: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}

export interface ManualOverrideInfo {
  override_decision: "APPROVE" | "REJECT";
  rationale: string;
  reviewer_email: string;
  reviewed_at: string;
}

export interface AuditRecord {
  created_at: string;
  application_id: string;
  decision: DecisionTier | string;
  approval_probability: number;
  risk_band: RiskBand | string;
  estimated_monthly_emi: number;
  model_version: string;
  latency_ms: number;
  actor_email: string;
  policy_flags: string[];
  top_reasons: ReasonFactor[];
  payload: LoanApplicationPayload;
  override: ManualOverrideInfo | null;
}

export interface PaginatedAuditResponse {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  limit: number;
  offset: number;
  items: AuditRecord[];
}

export interface DriftFeatureStatus {
  feature: string;
  kind: "numeric" | "categorical";
  psi: number;
  p_value: number;
  reference_mean: number | null;
  current_mean: number | null;
  warning: boolean;
  drifted: boolean;
}

export interface DriftReportResponse {
  evaluated_at: string;
  sample_count: number;
  reference_sample_count: number;
  overall_drift_detected: boolean;
  drifted_features_count: number;
  prediction_psi: number | null;
  features: DriftFeatureStatus[];
  html_report_path: string | null;
}

export interface MetricsOverviewResponse {
  total_predictions: number;
  decision_breakdown: Record<string, number>;
  override_count: number;
  avg_latency_ms: number;
  avg_approval_probability: number;
  training_metrics: {
    model_version: string;
    cv_summary: Record<
      string,
      {
        cv_roc_auc: number;
        cv_pr_auc: number;
        cv_f1: number;
        cv_precision: number;
        cv_recall: number;
      }
    >;
    test_metrics: {
      winning_model: string;
      roc_auc: number;
      pr_auc: number;
      brier_score?: number;
      ece?: number;
      precision: number;
      recall: number;
      f1: number;
      auto_approve_threshold: number;
      manual_review_threshold: number;
    };
    fairness_audit: Record<string, Record<string, number>>;
  } | null;
}
