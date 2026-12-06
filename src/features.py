"""Domain-specific banking feature engineering for CreditWise."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import DEFAULT_ANNUAL_INTEREST_RATE


def compute_monthly_emi(
    loan_amount: pd.Series,
    loan_term_months: pd.Series,
    annual_rate: float = DEFAULT_ANNUAL_INTEREST_RATE,
) -> pd.Series:
    """Compute standard amortized monthly EMI safely handling nulls or zero terms."""
    monthly_rate = annual_rate / 12.0
    term = loan_term_months.fillna(48.0).clip(lower=1.0)
    principal = loan_amount.fillna(0.0).clip(lower=0.0)
    factor = np.power(1.0 + monthly_rate, term)
    return principal * (monthly_rate * factor) / np.maximum(factor - 1.0, 1e-9)


def _safe_float(val: object, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        fval = float(val)  # type: ignore[arg-type]
        return default if np.isnan(fval) else fval
    except (TypeError, ValueError):
        return default


def add_banking_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add underwriting financial ratios without mutating the caller's DataFrame."""
    out = df.copy()

    if len(out) == 1:
        row = out.iloc[0]
        app_inc = _safe_float(row.get("Applicant_Income"), 0.0)
        coapp_inc = _safe_float(row.get("Coapplicant_Income"), 0.0)
        loan_amt = _safe_float(row.get("Loan_Amount"), 0.0)
        collateral = _safe_float(row.get("Collateral_Value"), 0.0)
        savings = _safe_float(row.get("Savings"), 0.0)
        dependents = _safe_float(row.get("Dependents"), 0.0)
        loan_term = max(_safe_float(row.get("Loan_Term"), 48.0), 1.0)

        monthly_rate = DEFAULT_ANNUAL_INTEREST_RATE / 12.0
        factor = float(np.power(1.0 + monthly_rate, loan_term))
        principal = max(loan_amt, 0.0)
        emi = principal * (monthly_rate * factor) / max(factor - 1.0, 1e-9)
        total_income = app_inc + coapp_inc

        out["Total_Income"] = total_income
        out["Loan_to_Income"] = loan_amt / max(total_income * 12.0, 1.0)
        out["Loan_to_Collateral"] = loan_amt / max(collateral, 1.0)
        out["Estimated_Monthly_EMI"] = emi
        out["EMI_to_Income"] = emi / max(total_income, 1.0)
        out["Savings_to_Loan"] = savings / max(loan_amt, 1.0)
        out["Income_per_Dependent"] = total_income / (max(dependents, 0.0) + 1.0)
        return out

    app_inc_s = pd.to_numeric(out.get("Applicant_Income", 0.0), errors="coerce").fillna(0.0)
    coapp_inc_s = pd.to_numeric(out.get("Coapplicant_Income", 0.0), errors="coerce").fillna(0.0)
    loan_amt_s = pd.to_numeric(out.get("Loan_Amount", 0.0), errors="coerce").fillna(0.0)
    collateral_s = pd.to_numeric(out.get("Collateral_Value", 0.0), errors="coerce").fillna(0.0)
    savings_s = pd.to_numeric(out.get("Savings", 0.0), errors="coerce").fillna(0.0)
    dependents_s = pd.to_numeric(out.get("Dependents", 0.0), errors="coerce").fillna(0.0)
    loan_term_s = pd.to_numeric(out.get("Loan_Term", 48.0), errors="coerce").fillna(48.0)

    total_income_s = app_inc_s + coapp_inc_s
    emi_s = compute_monthly_emi(loan_amt_s, loan_term_s)

    out["Total_Income"] = total_income_s
    out["Loan_to_Income"] = loan_amt_s / np.maximum(total_income_s * 12.0, 1.0)
    out["Loan_to_Collateral"] = loan_amt_s / np.maximum(collateral_s, 1.0)
    out["Estimated_Monthly_EMI"] = emi_s
    out["EMI_to_Income"] = emi_s / np.maximum(total_income_s, 1.0)
    out["Savings_to_Loan"] = savings_s / np.maximum(loan_amt_s, 1.0)
    out["Income_per_Dependent"] = total_income_s / (dependents_s.clip(lower=0.0) + 1.0)

    return out


try:
    from sklearn.base import BaseEstimator, TransformerMixin

    class BankingFeatureEngineer(BaseEstimator, TransformerMixin):
        """Sklearn-compatible transformer for leak-free pipeline integration."""

        def fit(self, X: pd.DataFrame, y=None):
            return self

        def transform(self, X: pd.DataFrame) -> pd.DataFrame:
            return add_banking_features(X)

except ImportError:  # Allows feature helpers to run in lightweight environments without sklearn
    BankingFeatureEngineer = None  # type: ignore[assignment,misc]
