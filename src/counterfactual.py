"""Policy-aware counterfactual generator ("Path to Approval") for CreditWise."""

from __future__ import annotations

from typing import Any

import pandas as pd

from api.rules import evaluate_policy_rules, route_decision
from api.schemas import LoanApplicationRequest
from src.config import (
    AUTO_APPROVE_THRESHOLD,
    MANUAL_REVIEW_THRESHOLD,
)
from src.features import add_banking_features

LEVER_LABELS = {
    "Credit_Score": "Credit Score",
    "Loan_Amount": "Requested Loan Amount",
    "DTI_Ratio": "Debt-to-Income (DTI) Ratio",
    "Loan_Term": "Loan Term (Months)",
    "Savings": "Liquid Savings",
    "Collateral_Value": "Collateral Value",
    "Coapplicant_Income": "Co-applicant Monthly Income",
}


def _format_delta(feature: str, old_val: float, new_val: float) -> str:
    diff = new_val - old_val
    if feature == "DTI_Ratio":
        return f"{diff * 100:+.0f} percentage pts"
    if feature == "Credit_Score":
        return f"{diff:+.0f} pts"
    if feature == "Loan_Term":
        return f"{diff:+.0f} months"
    pct = (diff / max(abs(old_val), 1.0)) * 100.0
    return f"{diff:+,.0f} ({pct:+.0f}%)"


def _lever_rationale(feature: str, old_val: float, new_val: float) -> str:
    if feature == "Credit_Score":
        return f"Improve bureau score from {old_val:.0f} to {new_val:.0f} to strengthen repayment profile."
    if feature == "Loan_Amount":
        return f"Reduce requested principal from {old_val:,.0f} to {new_val:,.0f} to lower LTI & EMI burden."
    if feature == "DTI_Ratio":
        return f"Pay down existing obligations to reduce DTI from {old_val * 100:.0f}% to {new_val * 100:.0f}%."
    if feature == "Loan_Term":
        return f"Extend repayment tenure from {old_val:.0f} to {new_val:.0f} months to reduce monthly EMI."
    if feature == "Savings":
        return f"Increase liquid savings reserve from {old_val:,.0f} to {new_val:,.0f}."
    if feature == "Collateral_Value":
        return f"Pledge additional collateral ({old_val:,.0f} -> {new_val:,.0f}) to improve LTV coverage."
    return f"Adjust {feature.replace('_', ' ')} from {old_val:,.0f} to {new_val:,.0f}."


def _build_single_levers(base: dict[str, Any]) -> dict[str, list[Any]]:
    levers: dict[str, list[Any]] = {}

    cs = float(base["Credit_Score"])
    cs_raw = [cs + 30.0, cs + 60.0, 660.0, 700.0, 740.0, 780.0]
    cs_targets = sorted({min(850.0, round(v, 0)) for v in cs_raw if min(850.0, v) > cs and v <= 780.0})
    if not cs_targets and cs < 850.0:
        cs_targets = [min(850.0, cs + 30.0)]
    if cs_targets:
        levers["Credit_Score"] = cs_targets

    loan = float(base["Loan_Amount"])
    loan_targets = sorted(
        {
            round(max(500.0, loan * mult), -2)
            for mult in (0.85, 0.70, 0.50, 0.35, 0.30)
            if round(max(500.0, loan * mult), -2) < loan
        },
        reverse=True,
    )
    if loan_targets:
        levers["Loan_Amount"] = loan_targets

    dti = float(base["DTI_Ratio"])
    dti_raw = [dti - 0.08, dti - 0.15, 0.34, 0.30, 0.25]
    dti_targets = sorted(
        {round(max(0.15, v), 2) for v in dti_raw if round(max(0.15, v), 2) < dti},
        reverse=True,
    )
    if dti_targets:
        levers["DTI_Ratio"] = dti_targets

    term = int(base["Loan_Term"])
    term_targets = [t for t in (48, 60, 72, 84) if t > term]
    if term_targets:
        levers["Loan_Term"] = term_targets

    sav = float(base["Savings"])
    sav_targets = sorted({round(max(sav * 2.0, loan * 0.5), -2), round(max(sav * 3.0, loan * 0.8), -2)})
    sav_targets = [v for v in sav_targets if v > sav]
    if sav_targets:
        levers["Savings"] = sav_targets

    col = float(base["Collateral_Value"])
    col_targets = sorted({round(max(col * 1.5, loan * 1.1), -2), round(max(col * 2.0, loan * 1.5), -2)})
    col_targets = [v for v in col_targets if v > col]
    if col_targets:
        levers["Collateral_Value"] = col_targets

    total_inc = float(base["Applicant_Income"]) + float(base["Coapplicant_Income"])
    if base["Employment_Status"] == "Unemployed" and float(base["Coapplicant_Income"]) <= 0:
        levers["Coapplicant_Income"] = [round(max(4000.0, loan * 0.25), -2)]
    elif total_inc < 12000.0 and float(base["Coapplicant_Income"]) < 4000.0:
        levers["Coapplicant_Income"] = [4000.0, 6000.0]

    return levers


def _normalized_cost(base: dict[str, Any], cand: dict[str, Any], changed: list[str]) -> float:
    scales = {
        "Credit_Score": 100.0,
        "DTI_Ratio": 0.20,
        "Loan_Amount": max(float(base["Loan_Amount"]), 1000.0),
        "Loan_Term": 60.0,
        "Savings": max(float(base["Loan_Amount"]), 1000.0),
        "Collateral_Value": max(float(base["Loan_Amount"]), 1000.0),
        "Coapplicant_Income": max(float(base["Applicant_Income"]) + 3000.0, 3000.0),
    }
    return sum(abs(float(cand[k]) - float(base[k])) / scales.get(k, 1.0) for k in changed)


def _select_representative(vals: list[Any], count: int = 3) -> list[Any]:
    if len(vals) <= count:
        return vals
    idxs = sorted({0, len(vals) // 2, len(vals) - 1})
    return [vals[i] for i in idxs]


def generate_counterfactual(
    bundle: dict[str, Any],
    application: LoanApplicationRequest,
) -> dict[str, Any]:
    """Find minimal actionable adjustments flipping AUTO_REJECT/MANUAL_REVIEW toward approval."""
    model_pipe = bundle["calibrated_pipeline"]
    auto_thresh = float(bundle.get("auto_approve_threshold", AUTO_APPROVE_THRESHOLD))
    review_thresh = float(bundle.get("manual_review_threshold", MANUAL_REVIEW_THRESHOLD))

    base = application.model_dump()
    base_df = pd.DataFrame([base])
    current_prob = float(model_pipe.predict_proba(base_df)[:, 1][0])
    current_flags, current_hard_reject = evaluate_policy_rules(application)
    current_decision, _ = route_decision(
        current_prob, auto_thresh, review_thresh, current_flags, current_hard_reject
    )
    current_emi = round(float(add_banking_features(base_df)["Estimated_Monthly_EMI"].iloc[0]), 2)

    if current_decision == "AUTO_APPROVE":
        return {
            "already_approved": True,
            "achievable": True,
            "current_decision": current_decision,
            "current_probability": round(current_prob, 4),
            "target_threshold": auto_thresh,
            "projected_decision": current_decision,
            "projected_probability": round(current_prob, 4),
            "projected_emi": current_emi,
            "changes": [],
        }

    levers = _build_single_levers(base)
    candidates: list[tuple[dict[str, Any], list[str]]] = []

    # 1-feature edits
    for feat, vals in levers.items():
        for val in vals:
            cand = dict(base)
            cand[feat] = val
            candidates.append((cand, [feat]))

    # 2-feature combinations across primary actionable levers
    core_feats = [f for f in ("Credit_Score", "DTI_Ratio", "Loan_Amount", "Loan_Term", "Savings", "Collateral_Value") if f in levers]
    for i, f1 in enumerate(core_feats):
        for f2 in core_feats[i + 1 :]:
            for v1 in _select_representative(levers[f1], 3):
                for v2 in _select_representative(levers[f2], 3):
                    cand = dict(base)
                    cand[f1] = v1
                    cand[f2] = v2
                    candidates.append((cand, [f1, f2]))

    # 3-feature combinations across core underwriting levers
    triples: list[tuple[str, str, str]] = [
        ("Credit_Score", "DTI_Ratio", "Loan_Amount"),
        ("Credit_Score", "Loan_Amount", "Loan_Term"),
        ("DTI_Ratio", "Loan_Amount", "Loan_Term"),
        ("Credit_Score", "DTI_Ratio", "Savings"),
    ]
    for t1, t2, t3 in triples:
        if t1 in levers and t2 in levers and t3 in levers:
            for v1 in _select_representative(levers[t1], 2):
                for v2 in _select_representative(levers[t2], 2):
                    for v3 in _select_representative(levers[t3], 2):
                        cand = dict(base)
                        cand[t1] = v1
                        cand[t2] = v2
                        cand[t3] = v3
                        candidates.append((cand, [t1, t2, t3]))

    # 4-feature full horizon search (Credit_Score up to 780, DTI down to 0.25, Loan_Amount down to 30%, Term up to 84m, plus Coapplicant_Income when needed)
    quad_groups: list[list[str]] = [
        [f for f in ("Credit_Score", "DTI_Ratio", "Loan_Amount", "Loan_Term") if f in levers],
        [f for f in ("Credit_Score", "DTI_Ratio", "Loan_Amount", "Coapplicant_Income") if f in levers],
    ]
    for quad_feats in quad_groups:
        if len(quad_feats) >= 3:
            for idx_step in (0.5, 1.0):
                cand = dict(base)
                for qf in quad_feats:
                    vals = levers[qf]
                    pick_idx = min(len(vals) - 1, max(0, int((len(vals) - 1) * idx_step)))
                    cand[qf] = vals[pick_idx]
                candidates.append((cand, quad_feats))

    if not candidates:
        return {
            "already_approved": False,
            "achievable": False,
            "current_decision": current_decision,
            "current_probability": round(current_prob, 4),
            "target_threshold": auto_thresh,
            "projected_decision": current_decision,
            "projected_probability": round(current_prob, 4),
            "projected_emi": current_emi,
            "changes": [],
        }

    cand_df = pd.DataFrame([c[0] for c in candidates])
    cand_probs = model_pipe.predict_proba(cand_df)[:, 1]
    cand_emis = add_banking_features(cand_df)["Estimated_Monthly_EMI"].to_numpy()

    approved_hits: list[tuple[int, float, int, float, str]] = []
    review_hits: list[tuple[int, float, int, float, str]] = []
    best_fallback: tuple[float, int, str] | None = None

    for idx, (cand_dict, changed_feats) in enumerate(candidates):
        cand_app = LoanApplicationRequest(**cand_dict)
        flags, hard_rej = evaluate_policy_rules(cand_app)
        prob = float(cand_probs[idx])
        decision, _ = route_decision(prob, auto_thresh, review_thresh, flags, hard_rej)

        if not hard_rej and (best_fallback is None or prob > best_fallback[0]):
            best_fallback = (prob, idx, decision)

        cost = _normalized_cost(base, cand_dict, changed_feats)
        if decision == "AUTO_APPROVE":
            approved_hits.append((len(changed_feats), cost, idx, prob, decision))
        elif decision == "MANUAL_REVIEW":
            review_hits.append((len(changed_feats), cost, idx, prob, decision))

    if approved_hits:
        approved_hits.sort(key=lambda item: (item[0], item[1]))
        _, _, best_idx, best_prob, best_decision = approved_hits[0]
        achievable = True
    elif review_hits:
        review_hits.sort(key=lambda item: (item[0], item[1], -item[3]))
        _, _, best_idx, best_prob, best_decision = review_hits[0]
        achievable = False
    elif best_fallback is not None:
        best_prob, best_idx, best_decision = best_fallback
        achievable = False
    else:
        return {
            "already_approved": False,
            "achievable": False,
            "current_decision": current_decision,
            "current_probability": round(current_prob, 4),
            "target_threshold": auto_thresh,
            "projected_decision": current_decision,
            "projected_probability": round(current_prob, 4),
            "projected_emi": current_emi,
            "changes": [],
        }

    best_cand, best_changed = candidates[best_idx]
    changes = [
        {
            "feature": feat,
            "label": LEVER_LABELS.get(feat, feat.replace("_", " ")),
            "current_value": base[feat],
            "suggested_value": best_cand[feat],
            "delta_display": _format_delta(feat, float(base[feat]), float(best_cand[feat])),
            "rationale": _lever_rationale(feat, float(base[feat]), float(best_cand[feat])),
        }
        for feat in best_changed[:4]
    ]

    return {
        "already_approved": False,
        "achievable": achievable,
        "current_decision": current_decision,
        "current_probability": round(current_prob, 4),
        "target_threshold": auto_thresh if achievable else review_thresh,
        "projected_decision": best_decision,
        "projected_probability": round(float(best_prob), 4),
        "projected_emi": round(float(cand_emis[best_idx]), 2),
        "changes": changes,
    }
