"""Statistical data and prediction drift monitoring (PSI, KS-test, Chi-square)."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from src.config import (
    CHI2_PVALUE_THRESHOLD,
    DRIFT_REPORTS_DIR,
    KS_PVALUE_THRESHOLD,
    MODEL_CATEGORICAL_COLS,
    PSI_DRIFT_THRESHOLD,
    PSI_WARNING_THRESHOLD,
    RAW_NUMERIC_COLS,
    REFERENCE_PROFILE_PATH,
)


def compute_psi(expected_counts: np.ndarray, actual_counts: np.ndarray, eps: float = 1e-6) -> float:
    """Compute Population Stability Index across aligned histogram bins."""
    exp_pct = np.maximum(expected_counts / max(expected_counts.sum(), 1.0), eps)
    act_pct = np.maximum(actual_counts / max(actual_counts.sum(), 1.0), eps)
    return float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))


def build_reference_profile(
    X_train: pd.DataFrame,
    train_probs: np.ndarray | None = None,
    *,
    output_path: Path = REFERENCE_PROFILE_PATH,
    bins: int = 10,
) -> dict[str, Any]:
    """Build leak-free reference distribution profile strictly from training data."""
    numeric_profiles: dict[str, dict[str, Any]] = {}
    for col in RAW_NUMERIC_COLS:
        if col not in X_train.columns:
            continue
        series = pd.to_numeric(X_train[col], errors="coerce").dropna()
        if series.empty:
            continue
        quantiles = np.linspace(0.0, 1.0, bins + 1)
        edges = np.unique(np.quantile(series.to_numpy(dtype=float), quantiles))
        if len(edges) < 2:
            edges = np.array([float(series.min()) - 0.5, float(series.max()) + 0.5])
        edges[0] = -np.inf
        edges[-1] = np.inf
        counts, _ = np.histogram(series.to_numpy(dtype=float), bins=edges)
        numeric_profiles[col] = {
            "edges": [None if np.isneginf(e) or np.isposinf(e) else round(float(e), 6) for e in edges],
            "counts": [int(c) for c in counts],
            "mean": round(float(series.mean()), 4),
            "std": round(float(series.std(ddof=0)), 4),
            "sample": [round(float(v), 4) for v in series.sample(min(len(series), 500), random_state=42).tolist()],
        }

    categorical_profiles: dict[str, dict[str, int]] = {}
    for col in MODEL_CATEGORICAL_COLS:
        if col not in X_train.columns:
            continue
        vc = X_train[col].dropna().astype(str).value_counts().to_dict()
        categorical_profiles[col] = {str(k): int(v) for k, v in vc.items()}

    prob_profile: dict[str, Any] = {}
    if train_probs is not None and len(train_probs) > 0:
        prob_arr = np.asarray(train_probs, dtype=float)
        prob_edges = np.linspace(0.0, 1.0, bins + 1)
        prob_counts, _ = np.histogram(prob_arr, bins=prob_edges)
        prob_profile = {
            "edges": [round(float(e), 4) for e in prob_edges],
            "counts": [int(c) for c in prob_counts],
            "mean": round(float(prob_arr.mean()), 4),
        }

    profile = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sample_size": int(len(X_train)),
        "numeric": numeric_profiles,
        "categorical": categorical_profiles,
        "prediction_probability": prob_profile,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


def _render_html_report(summary: dict[str, Any]) -> str:
    rows = []
    for item in summary["features"]:
        status_color = "#dc2626" if item["drifted"] else ("#d97706" if item["warning"] else "#059669")
        status_label = "DRIFT" if item["drifted"] else ("WARN" if item["warning"] else "OK")
        rows.append(
            f"<tr><td>{html.escape(item['feature'])}</td>"
            f"<td>{html.escape(item['kind'])}</td>"
            f"<td>{item['psi']:.4f}</td>"
            f"<td>{item['p_value']:.4f}</td>"
            f"<td style='color:{status_color};font-weight:600'>{status_label}</td></tr>"
        )
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>CreditWise Drift Report</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#0f172a}"
        "table{border-collapse:collapse;width:100%;margin-top:1rem}"
        "th,td{border:1px solid #e2e8f0;padding:8px 12px;text-align:left}"
        "th{background:#f8fafc}</style></head><body>"
        f"<h1>CreditWise Drift Report</h1>"
        f"<p>Evaluated at {html.escape(summary['evaluated_at'])} | Samples: {summary['sample_count']} "
        f"| Drifted features: {summary['drifted_features_count']}</p>"
        "<table><thead><tr><th>Feature</th><th>Type</th><th>PSI</th><th>p-value</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></body></html>"
    )


def evaluate_drift(
    current_df: pd.DataFrame,
    *,
    current_probs: np.ndarray | None = None,
    reference_profile_path: Path = REFERENCE_PROFILE_PATH,
    save_html: bool = True,
) -> dict[str, Any]:
    """Compare live production payloads against training reference profile."""
    if not reference_profile_path.exists():
        raise FileNotFoundError(
            f"Reference profile missing at {reference_profile_path}. Run `python -m src.train` first."
        )
    profile = json.loads(reference_profile_path.read_text(encoding="utf-8"))
    features_report: list[dict[str, Any]] = []

    if current_df.empty:
        return {
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "sample_count": 0,
            "reference_sample_count": profile.get("sample_size", 0),
            "overall_drift_detected": False,
            "drifted_features_count": 0,
            "prediction_psi": None,
            "features": [],
            "html_report_path": None,
        }

    for col, ref in profile.get("numeric", {}).items():
        if col not in current_df.columns:
            continue
        cur = pd.to_numeric(current_df[col], errors="coerce").dropna().to_numpy(dtype=float)
        if len(cur) < 5:
            continue
        edges = np.array(
            [-np.inf if i == 0 else (np.inf if i == len(ref["edges"]) - 1 else float(v)) for i, v in enumerate(ref["edges"])],
            dtype=float,
        )
        act_counts, _ = np.histogram(cur, bins=edges)
        exp_counts = np.asarray(ref["counts"], dtype=float)
        psi = compute_psi(exp_counts, act_counts)
        ref_sample = np.asarray(ref.get("sample", []), dtype=float)
        p_val = float(stats.ks_2samp(ref_sample, cur).pvalue) if len(ref_sample) >= 5 else 1.0
        drifted = psi >= PSI_DRIFT_THRESHOLD or p_val < KS_PVALUE_THRESHOLD
        warning = (not drifted) and (psi >= PSI_WARNING_THRESHOLD)
        features_report.append(
            {
                "feature": col,
                "kind": "numeric",
                "psi": round(psi, 4),
                "p_value": round(p_val, 4),
                "reference_mean": ref.get("mean"),
                "current_mean": round(float(cur.mean()), 4),
                "warning": bool(warning),
                "drifted": bool(drifted),
            }
        )

    for col, ref_counts in profile.get("categorical", {}).items():
        if col not in current_df.columns:
            continue
        cur_series = current_df[col].dropna().astype(str)
        if len(cur_series) < 5:
            continue
        cur_counts_map = cur_series.value_counts().to_dict()
        cats = sorted(set(ref_counts.keys()) | set(cur_counts_map.keys()))
        exp_arr = np.array([ref_counts.get(c, 0) for c in cats], dtype=float)
        act_arr = np.array([cur_counts_map.get(c, 0) for c in cats], dtype=float)
        psi = compute_psi(exp_arr, act_arr)
        obs_arr = np.maximum(act_arr, 1e-6)
        exp_base = np.maximum(exp_arr, 1e-6)
        exp_scaled = exp_base * (obs_arr.sum() / exp_base.sum())
        _, p_val = stats.chisquare(f_obs=obs_arr, f_exp=exp_scaled)
        p_val_f = float(p_val) if np.isfinite(p_val) else 1.0
        drifted = psi >= PSI_DRIFT_THRESHOLD or p_val_f < CHI2_PVALUE_THRESHOLD
        warning = (not drifted) and (psi >= PSI_WARNING_THRESHOLD)
        features_report.append(
            {
                "feature": col,
                "kind": "categorical",
                "psi": round(psi, 4),
                "p_value": round(p_val_f, 4),
                "reference_mean": None,
                "current_mean": None,
                "warning": bool(warning),
                "drifted": bool(drifted),
            }
        )

    pred_psi: float | None = None
    prob_ref = profile.get("prediction_probability") or {}
    if current_probs is not None and len(current_probs) >= 5 and prob_ref.get("edges"):
        edges = np.asarray(prob_ref["edges"], dtype=float)
        act_p, _ = np.histogram(np.asarray(current_probs, dtype=float), bins=edges)
        exp_p = np.asarray(prob_ref["counts"], dtype=float)
        pred_psi = round(compute_psi(exp_p, act_p), 4)

    drifted_count = sum(1 for item in features_report if item["drifted"])
    overall_drift = drifted_count > 0 or (pred_psi is not None and pred_psi >= PSI_DRIFT_THRESHOLD)

    result: dict[str, Any] = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "sample_count": int(len(current_df)),
        "reference_sample_count": int(profile.get("sample_size", 0)),
        "overall_drift_detected": bool(overall_drift),
        "drifted_features_count": int(drifted_count),
        "prediction_psi": pred_psi,
        "features": sorted(features_report, key=lambda x: x["psi"], reverse=True),
        "html_report_path": None,
    }

    if save_html:
        DRIFT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        html_path = DRIFT_REPORTS_DIR / f"drift_{stamp}.html"
        html_path.write_text(_render_html_report(result), encoding="utf-8")
        result["html_report_path"] = str(html_path)

    return result
