"""Central configuration for CreditWise ML pipeline and policy engine."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = PROJECT_ROOT / "data" / "loan_approval_data.csv"
SOURCES_CONFIG_PATH = PROJECT_ROOT / "data" / "sources.yaml"
HARMONIZED_DATA_PATH = PROJECT_ROOT / "data" / "processed" / "harmonized_loans.parquet"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
MODEL_BUNDLE_PATH = ARTIFACTS_DIR / "model_bundle.joblib"
METRICS_PATH = ARTIFACTS_DIR / "metrics.json"
REFERENCE_PROFILE_PATH = ARTIFACTS_DIR / "reference_profile.json"
AUDIT_DB_PATH = PROJECT_ROOT / "logs" / "predictions.db"
DRIFT_REPORTS_DIR = PROJECT_ROOT / "logs" / "drift_reports"

TARGET_COL = "Loan_Approved"
SOURCE_COL = "Source_Dataset"
ID_COLS = ["Applicant_ID"]

# Excluded from model training to prevent disparate impact; kept for fairness audits only.
PROTECTED_COLS = ["Gender", "Marital_Status"]

RAW_NUMERIC_COLS = [
    "Applicant_Income",
    "Coapplicant_Income",
    "Age",
    "Dependents",
    "Credit_Score",
    "Existing_Loans",
    "DTI_Ratio",
    "Savings",
    "Collateral_Value",
    "Loan_Amount",
    "Loan_Term",
]

ENGINEERED_NUMERIC_COLS = [
    "Total_Income",
    "Loan_to_Income",
    "Loan_to_Collateral",
    "Estimated_Monthly_EMI",
    "EMI_to_Income",
    "Savings_to_Loan",
    "Income_per_Dependent",
]

MODEL_NUMERIC_COLS = RAW_NUMERIC_COLS + ENGINEERED_NUMERIC_COLS

MODEL_CATEGORICAL_COLS = [
    "Employment_Status",
    "Loan_Purpose",
    "Property_Area",
    "Education_Level",
    "Employer_Category",
]

# Validated category values grounded in loan_approval_data.csv and synchronized with api/schemas.py
EMPLOYMENT_STATUS_VALUES = ("Salaried", "Self-employed", "Contract", "Unemployed")
MARITAL_STATUS_VALUES = ("Married", "Single")
LOAN_PURPOSE_VALUES = ("Personal", "Car", "Business", "Home", "Education")
PROPERTY_AREA_VALUES = ("Urban", "Semiurban", "Rural")
EDUCATION_LEVEL_VALUES = ("Graduate", "Not Graduate")
GENDER_VALUES = ("Male", "Female")
EMPLOYER_CATEGORY_VALUES = ("Private", "Government", "Unemployed", "MNC", "Business")

CATEGORICAL_DOMAIN_MAP: dict[str, tuple[str, ...]] = {
    "Employment_Status": EMPLOYMENT_STATUS_VALUES,
    "Loan_Purpose": LOAN_PURPOSE_VALUES,
    "Property_Area": PROPERTY_AREA_VALUES,
    "Education_Level": EDUCATION_LEVEL_VALUES,
    "Employer_Category": EMPLOYER_CATEGORY_VALUES,
    "Gender": GENDER_VALUES,
    "Marital_Status": MARITAL_STATUS_VALUES,
}

# Default 3-tier underwriting thresholds (can be overridden by cost-tuned threshold in model bundle)
AUTO_APPROVE_THRESHOLD = 0.72
MANUAL_REVIEW_THRESHOLD = 0.42

# Deterministic banking policy limits
DEFAULT_ANNUAL_INTEREST_RATE = 0.105
MIN_APPLICANT_AGE = 21
MAX_APPLICANT_AGE = 65
HARD_MIN_CREDIT_SCORE = 520
HARD_MAX_DTI_RATIO = 0.65

# Drift detection thresholds
PSI_WARNING_THRESHOLD = 0.10
PSI_DRIFT_THRESHOLD = 0.25
KS_PVALUE_THRESHOLD = 0.01
CHI2_PVALUE_THRESHOLD = 0.01
