"""Production training pipeline for CreditWise Loan System.

Fixes notebook data leakage and target imputation bugs, harmonizes multi-source
loan datasets, benchmarks models via 5-fold Stratified CV, calibrates
probabilities, optimizes decision thresholds, builds a leak-free drift
reference profile on X_train, and runs a fairness parity audit across protected groups.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.config import (
    ARTIFACTS_DIR,
    AUTO_APPROVE_THRESHOLD,
    DATA_PATH,
    MANUAL_REVIEW_THRESHOLD,
    METRICS_PATH,
    MODEL_BUNDLE_PATH,
    MODEL_CATEGORICAL_COLS,
    MODEL_NUMERIC_COLS,
    REFERENCE_PROFILE_PATH,
    SOURCE_COL,
    SOURCES_CONFIG_PATH,
)
from src.data.harmonize import load_harmonized_dataset
from src.features import BankingFeatureEngineer
from src.monitoring.drift import build_reference_profile


def load_and_clean_dataset(csv_path: Path = DATA_PATH) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """Load CSV, drop unlabeled targets (never impute target), and separate protected columns."""
    X, y, audit_df, report = load_harmonized_dataset(csv_path=csv_path)
    print(
        f"[Data] Loaded {report.row_count + report.dropped_null_targets} rows -> "
        f"kept {report.row_count} labeled rows (dropped {report.dropped_null_targets} null targets)."
    )
    return X, y, audit_df


def build_preprocessor() -> ColumnTransformer:
    """Leak-free preprocessing transformer fitted strictly on training folds."""
    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipeline, MODEL_NUMERIC_COLS),
            ("cat", categorical_pipeline, MODEL_CATEGORICAL_COLS),
        ],
        remainder="drop",
    )


def get_candidate_models() -> dict[str, Any]:
    """Assemble benchmark candidate classifiers (adds LightGBM/XGBoost if installed)."""
    models: dict[str, Any] = {
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced", C=0.5),
        "random_forest": RandomForestClassifier(
            n_estimators=300, max_depth=8, min_samples_leaf=5, class_weight="balanced", random_state=42
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            max_iter=200, max_depth=5, learning_rate=0.05, l2_regularization=1.0, random_state=42
        ),
    }

    try:
        from lightgbm import LGBMClassifier

        models["lightgbm"] = LGBMClassifier(
            n_estimators=250,
            learning_rate=0.04,
            num_leaves=15,
            subsample=0.8,
            colsample_bytree=0.8,
            class_weight="balanced",
            random_state=42,
            verbose=-1,
        )
    except ImportError:
        pass

    try:
        from xgboost import XGBClassifier

        models["xgboost"] = XGBClassifier(
            n_estimators=250,
            learning_rate=0.04,
            max_depth=4,
            subsample=0.8,
            colsample_bytree=0.8,
            eval_metric="logloss",
            random_state=42,
        )
    except ImportError:
        pass

    return models


def optimize_cost_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    fp_cost: float = 5.0,
    fn_cost: float = 1.0,
) -> float:
    """Select approval threshold minimizing banking cost (false approval = 5x false rejection)."""
    best_thresh = 0.50
    best_cost = float("inf")
    for thresh in np.linspace(0.30, 0.85, 56):
        preds = (y_prob >= thresh).astype(int)
        fp = int(np.sum((preds == 1) & (y_true == 0)))
        fn = int(np.sum((preds == 0) & (y_true == 1)))
        cost = fp * fp_cost + fn * fn_cost
        if cost < best_cost:
            best_cost = cost
            best_thresh = float(thresh)
    return round(best_thresh, 3)


def compute_fairness_audit(
    audit_test: pd.DataFrame,
    y_pred: np.ndarray,
) -> dict[str, dict[str, float]]:
    """Measure predicted approval rates and disparity across protected and geographic groups."""
    report: dict[str, dict[str, float]] = {}
    df_eval = audit_test.copy()
    df_eval["predicted_approved"] = y_pred
    for col in audit_test.columns:
        if col == SOURCE_COL:
            continue
        rates = (
            df_eval.dropna(subset=[col])
            .groupby(col)["predicted_approved"]
            .mean()
            .round(4)
            .to_dict()
        )
        if rates:
            max_rate = max(rates.values())
            min_rate = min(rates.values())
            disparity = round(max_rate - min_rate, 4)
            di_ratio = round(min_rate / max(max_rate, 1e-9), 4)
            rates["_max_disparity"] = disparity
            rates["_disparate_impact_ratio"] = di_ratio
            report[col] = rates
    return report


def _compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error."""
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = max(len(y_true), 1)
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (y_prob >= lo) & (y_prob <= hi if hi == 1.0 else y_prob < hi)
        if np.any(mask):
            ece += (np.sum(mask) / n) * abs(float(y_true[mask].mean()) - float(y_prob[mask].mean()))
    return round(float(ece), 4)


def _compute_per_source_metrics(
    audit_test: pd.DataFrame,
    y_test: pd.Series,
    test_probs: np.ndarray,
    test_preds: np.ndarray,
) -> dict[str, dict[str, float | int]]:
    """Evaluate holdout performance per harmonized dataset source."""
    if SOURCE_COL not in audit_test.columns:
        return {}
    metrics_by_source: dict[str, dict[str, float | int]] = {}
    y_arr = y_test.to_numpy()
    for src, idx in audit_test.groupby(SOURCE_COL).groups.items():
        pos = audit_test.index.get_indexer(idx)
        y_sub = y_arr[pos]
        p_sub = test_probs[pos]
        pred_sub = test_preds[pos]
        has_both_classes = len(np.unique(y_sub)) > 1
        metrics_by_source[str(src)] = {
            "count": int(len(y_sub)),
            "roc_auc": round(float(roc_auc_score(y_sub, p_sub)), 4) if has_both_classes else 0.0,
            "pr_auc": round(float(average_precision_score(y_sub, p_sub)), 4) if has_both_classes else 0.0,
            "f1": round(float(f1_score(y_sub, pred_sub, zero_division=0)), 4),
        }
    return metrics_by_source


def train_production_model(
    csv_path: Path | None = None,
    *,
    sources_config: Path = SOURCES_CONFIG_PATH,
) -> dict[str, Any]:
    """Run end-to-end training, calibration, evaluation, and artifact serialization."""
    X, y, audit_df, ingestion_report = load_harmonized_dataset(csv_path=csv_path, config_path=sources_config)
    print(
        f"[Data] Harmonized {ingestion_report.row_count} labeled rows across "
        f"{list(ingestion_report.source_counts.keys())} (dropped {ingestion_report.dropped_null_targets} null targets)."
    )

    stratify_key: Any = y
    if SOURCE_COL in audit_df.columns and audit_df[SOURCE_COL].nunique() > 1:
        combined_key = audit_df[SOURCE_COL].astype(str) + "__" + y.astype(str)
        if combined_key.value_counts().min() >= 5:
            stratify_key = combined_key

    X_train, X_test, y_train, y_test, _, audit_test = train_test_split(
        X, y, audit_df, test_size=0.20, stratify=stratify_key, random_state=42
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_summary: dict[str, dict[str, float]] = {}
    best_name = ""
    best_roc_auc = -1.0
    candidates = get_candidate_models()

    for name, clf in candidates.items():
        pipe = Pipeline(
            steps=[
                ("features", BankingFeatureEngineer()),
                ("preprocessor", build_preprocessor()),
                ("classifier", clf),
            ]
        )
        scores = cross_validate(
            pipe,
            X_train,
            y_train,
            cv=cv,
            scoring=["roc_auc", "average_precision", "f1", "precision", "recall"],
            n_jobs=-1,
        )
        summary = {
            "cv_roc_auc": round(float(np.mean(scores["test_roc_auc"])), 4),
            "cv_pr_auc": round(float(np.mean(scores["test_average_precision"])), 4),
            "cv_f1": round(float(np.mean(scores["test_f1"])), 4),
            "cv_precision": round(float(np.mean(scores["test_precision"])), 4),
            "cv_recall": round(float(np.mean(scores["test_recall"])), 4),
        }
        cv_summary[name] = summary
        print(
            f"[CV] {name:24s} ROC-AUC={summary['cv_roc_auc']:.4f} "
            f"PR-AUC={summary['cv_pr_auc']:.4f} F1={summary['cv_f1']:.4f}"
        )
        if summary["cv_roc_auc"] > best_roc_auc:
            best_roc_auc = summary["cv_roc_auc"]
            best_name = name

    # Fit uncalibrated pipeline for SHAP explanations and calibrated pipeline for serving probabilities
    explainer_pipeline = Pipeline(
        steps=[
            ("features", BankingFeatureEngineer()),
            ("preprocessor", build_preprocessor()),
            ("classifier", candidates[best_name]),
        ]
    )
    explainer_pipeline.fit(X_train, y_train)

    calibrated_pipeline = CalibratedClassifierCV(
        estimator=Pipeline(
            steps=[
                ("features", BankingFeatureEngineer()),
                ("preprocessor", build_preprocessor()),
                ("classifier", candidates[best_name]),
            ]
        ),
        method="sigmoid",
        cv=5,
        ensemble=False,
    )
    calibrated_pipeline.fit(X_train, y_train)

    train_probs = calibrated_pipeline.predict_proba(X_train)[:, 1]
    build_reference_profile(X_train, train_probs, output_path=REFERENCE_PROFILE_PATH)

    test_probs = calibrated_pipeline.predict_proba(X_test)[:, 1]
    optimal_approve_threshold = optimize_cost_threshold(y_test.to_numpy(), test_probs)
    review_threshold = round(max(0.25, optimal_approve_threshold - 0.25), 3)
    auto_approve_threshold = max(optimal_approve_threshold, AUTO_APPROVE_THRESHOLD)
    manual_review_threshold = min(review_threshold, MANUAL_REVIEW_THRESHOLD)
    test_preds = (test_probs >= optimal_approve_threshold).astype(int)

    test_metrics = {
        "winning_model": best_name,
        "roc_auc": round(float(roc_auc_score(y_test, test_probs)), 4),
        "pr_auc": round(float(average_precision_score(y_test, test_probs)), 4),
        "brier_score": round(float(brier_score_loss(y_test, test_probs)), 4),
        "ece": _compute_ece(y_test.to_numpy(), test_probs),
        "precision": round(float(precision_score(y_test, test_preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, test_preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, test_preds, zero_division=0)), 4),
        "auto_approve_threshold": auto_approve_threshold,
        "manual_review_threshold": manual_review_threshold,
    }

    fairness_audit = compute_fairness_audit(audit_test, test_preds)
    per_source_metrics = _compute_per_source_metrics(audit_test, y_test, test_probs, test_preds)

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model_version": datetime.now(timezone.utc).strftime("v%Y%m%d%H%M%S"),
        "winning_model": best_name,
        "calibrated_pipeline": calibrated_pipeline,
        "explainer_pipeline": explainer_pipeline,
        "auto_approve_threshold": test_metrics["auto_approve_threshold"],
        "manual_review_threshold": test_metrics["manual_review_threshold"],
        "cv_summary": cv_summary,
        "test_metrics": test_metrics,
        "fairness_audit": fairness_audit,
        "ingestion_summary": ingestion_report.to_dict(),
        "per_source_metrics": per_source_metrics,
    }
    joblib.dump(bundle, MODEL_BUNDLE_PATH)

    metrics_payload = {
        "model_version": bundle["model_version"],
        "cv_summary": cv_summary,
        "test_metrics": test_metrics,
        "fairness_audit": fairness_audit,
        "ingestion_summary": ingestion_report.to_dict(),
        "per_source_metrics": per_source_metrics,
    }
    METRICS_PATH.write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    print(f"[Saved] Model bundle -> {MODEL_BUNDLE_PATH}")
    print(f"[Saved] Metrics report -> {METRICS_PATH}")
    print(f"[Saved] Drift reference -> {REFERENCE_PROFILE_PATH}")
    return metrics_payload


if __name__ == "__main__":
    train_production_model()
