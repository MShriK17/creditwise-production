"""Explainability utilities mapping model attributions to underwriting reason codes."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pandas as pd

FEATURE_REASON_MAP = {
    "Credit_Score": ("Strong credit bureau score", "Low credit bureau score"),
    "DTI_Ratio": ("Healthy debt-to-income ratio", "Elevated debt-to-income ratio"),
    "Total_Income": ("Strong combined household income", "Limited combined household income"),
    "Applicant_Income": ("Solid primary applicant income", "Low primary applicant income"),
    "Coapplicant_Income": ("Strong co-applicant income support", "Limited co-applicant income support"),
    "Loan_to_Income": ("Conservative loan-to-income multiple", "High loan amount relative to annual income"),
    "Loan_to_Collateral": ("Strong collateral coverage", "High loan-to-collateral ratio"),
    "EMI_to_Income": ("Manageable estimated monthly EMI", "Estimated EMI strains monthly income"),
    "Savings_to_Loan": ("Healthy savings reserve buffer", "Low savings reserve relative to loan"),
    "Savings": ("Strong liquid savings balance", "Limited liquid savings balance"),
    "Collateral_Value": ("Substantial pledged collateral", "Limited collateral value"),
    "Existing_Loans": ("Low existing debt obligations", "Multiple active existing loans"),
    "Employment_Status": ("Stable employment profile", "Higher-risk employment category"),
    "Employer_Category": ("Favorable employer profile", "Higher-risk employer category"),
    "Property_Area": ("Favorable property location", "Higher-risk property location"),
    "Education_Level": ("Favorable education indicator", "Education risk factor"),
    "Loan_Purpose": ("Lower-risk loan purpose", "Higher-risk loan purpose"),
}


def _base_feature_name(encoded_name: str) -> str:
    """Map ColumnTransformer output name back to its logical source feature."""
    cleaned = encoded_name.split("__", 1)[-1]
    for base in sorted(FEATURE_REASON_MAP.keys(), key=len, reverse=True):
        if cleaned == base or cleaned.startswith(f"{base}_"):
            return base
    return cleaned


def _human_reason(base_feature: str, impact: float) -> str:
    pos_text, neg_text = FEATURE_REASON_MAP.get(
        base_feature,
        (f"Favorable {base_feature.replace('_', ' ').lower()}", f"Unfavorable {base_feature.replace('_', ' ').lower()}"),
    )
    return pos_text if impact >= 0 else neg_text


def _fast_single_row_transform(pre: Any, feat_df: pd.DataFrame) -> np.ndarray | None:
    """Fast-path 1-row ColumnTransformer evaluation using fitted sklearn parameters."""
    if len(feat_df) != 1:
        return None
    try:
        from src.config import MODEL_CATEGORICAL_COLS, MODEL_NUMERIC_COLS

        num_pipe = pre.named_transformers_["num"]
        cat_pipe = pre.named_transformers_["cat"]
        num_imp = num_pipe.named_steps["imputer"]
        num_scaler = num_pipe.named_steps["scaler"]
        cat_imp = cat_pipe.named_steps["imputer"]
        cat_enc = cat_pipe.named_steps["encoder"]

        row = feat_df.iloc[0]
        num_vals = np.empty(len(MODEL_NUMERIC_COLS), dtype=np.float64)
        for i, col in enumerate(MODEL_NUMERIC_COLS):
            raw_v = row.get(col)
            if pd.isna(raw_v):
                fval = np.nan
            else:
                try:
                    fval = float(raw_v)
                except (TypeError, ValueError):
                    fval = np.nan
            if np.isnan(fval):
                fval = float(num_imp.statistics_[i])
            scale = float(num_scaler.scale_[i]) if num_scaler.scale_[i] != 0 else 1.0
            num_vals[i] = (fval - float(num_scaler.mean_[i])) / scale

        cat_parts: list[float] = []
        for i, col in enumerate(MODEL_CATEGORICAL_COLS):
            raw_c = row.get(col)
            val_str = str(cat_imp.statistics_[i]) if pd.isna(raw_c) else str(raw_c)
            cats = cat_enc.categories_[i]
            for cat in cats:
                cat_parts.append(1.0 if val_str == str(cat) else 0.0)

        return np.concatenate([num_vals, np.asarray(cat_parts, dtype=np.float64)]).reshape(1, -1)
    except Exception:
        return None


def build_tree_explainer(bundle: dict[str, Any] | None) -> Any | None:
    """Build and return a cached SHAP TreeExplainer for tree-based pipelines."""
    if not bundle:
        return None
    explainer_pipe = bundle.get("explainer_pipeline")
    if explainer_pipe is None:
        return None
    try:
        clf = explainer_pipe.named_steps["classifier"]
        if not hasattr(clf, "feature_importances_"):
            return None
        import shap

        return shap.TreeExplainer(clf)
    except Exception:
        return None


def explain_single_prediction(
    bundle: dict[str, Any],
    raw_df: pd.DataFrame,
    top_k: int = 3,
    cached_explainer: Any | None = None,
    X_feat: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Return top-k underwriting reason factors for a single-row DataFrame."""
    explainer_pipe = bundle.get("explainer_pipeline")
    if explainer_pipe is None:
        return heuristic_reasons(raw_df, top_k=top_k)

    try:
        fe = explainer_pipe.named_steps["features"]
        pre = explainer_pipe.named_steps["preprocessor"]
        clf = explainer_pipe.named_steps["classifier"]

        feat_df = X_feat if X_feat is not None else fe.transform(raw_df)
        X_trans = _fast_single_row_transform(pre, feat_df)
        if X_trans is None:
            X_trans = pre.transform(feat_df)
            if hasattr(X_trans, "toarray"):
                X_trans = X_trans.toarray()

        feature_names = bundle.get("_cached_feature_names")
        if feature_names is None:
            feature_names = list(pre.get_feature_names_out())
            bundle["_cached_feature_names"] = feature_names

        try:
            if hasattr(clf, "feature_importances_"):
                explainer = cached_explainer or bundle.get("_cached_tree_explainer")
                if explainer is None:
                    explainer = build_tree_explainer(bundle)
                    if explainer is not None:
                        bundle["_cached_tree_explainer"] = explainer
                if explainer is None:
                    return heuristic_reasons(raw_df, top_k=top_k)
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message="LightGBM binary classifier with TreeExplainer shap values output has changed",
                        category=UserWarning,
                    )
                    shap_vals = explainer.shap_values(X_trans)
                if isinstance(shap_vals, list):
                    vals = np.asarray(shap_vals[1])[0]
                elif np.ndim(shap_vals) == 3:
                    vals = np.asarray(shap_vals)[0, :, 1]
                else:
                    vals = np.asarray(shap_vals)[0]
            elif hasattr(clf, "coef_"):
                vals = np.asarray(clf.coef_[0]) * np.asarray(X_trans[0])
            else:
                return heuristic_reasons(raw_df, top_k=top_k)
        except Exception:
            if hasattr(clf, "coef_"):
                vals = np.asarray(clf.coef_[0]) * np.asarray(X_trans[0])
            else:
                return heuristic_reasons(raw_df, top_k=top_k)

        grouped: dict[str, float] = {}
        for name, val in zip(feature_names, vals):
            base = _base_feature_name(name)
            grouped[base] = grouped.get(base, 0.0) + float(val)

        ranked = sorted(grouped.items(), key=lambda item: abs(item[1]), reverse=True)[:top_k]
        return [
            {
                "feature": feat,
                "direction": "positive" if impact >= 0 else "negative",
                "impact": round(impact, 4),
                "reason": _human_reason(feat, impact),
            }
            for feat, impact in ranked
        ]
    except Exception:
        return heuristic_reasons(raw_df, top_k=top_k)


def heuristic_reasons(raw_df: pd.DataFrame, top_k: int = 3) -> list[dict[str, Any]]:
    """Deterministic fallback explanations when SHAP is unavailable."""
    row = raw_df.iloc[0]
    factors: list[tuple[str, float]] = []

    credit = float(row.get("Credit_Score", 675))
    factors.append(("Credit_Score", (credit - 680.0) / 100.0))

    dti = float(row.get("DTI_Ratio", 0.35))
    factors.append(("DTI_Ratio", (0.38 - dti) * 2.5))

    total_inc = float(row.get("Applicant_Income", 0)) + float(row.get("Coapplicant_Income", 0))
    loan_amt = float(row.get("Loan_Amount", 1))
    lti = loan_amt / max(total_inc * 12.0, 1.0)
    factors.append(("Loan_to_Income", (0.30 - lti) * 1.5))

    savings = float(row.get("Savings", 0))
    factors.append(("Savings_to_Loan", (savings / max(loan_amt, 1.0)) - 0.35))

    ranked = sorted(factors, key=lambda item: abs(item[1]), reverse=True)[:top_k]
    return [
        {
            "feature": feat,
            "direction": "positive" if impact >= 0 else "negative",
            "impact": round(impact, 4),
            "reason": _human_reason(feat, impact),
        }
        for feat, impact in ranked
    ]
