"""In-memory model registry with startup-cached SHAP TreeExplainer and fast single-row inference."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.config import MODEL_BUNDLE_PATH
from src.explain import _fast_single_row_transform, build_tree_explainer


def _optimize_single_row_threading(bundle: dict[str, Any] | None) -> None:
    """Force n_jobs=1 on tree models at serving time to avoid 1-row OpenMP overhead."""
    if not bundle:
        return
    pipelines: list[Any] = []
    explainer_pipe = bundle.get("explainer_pipeline")
    if explainer_pipe is not None:
        pipelines.append(explainer_pipe)
    calibrated = bundle.get("calibrated_pipeline")
    if calibrated is not None:
        for cc in getattr(calibrated, "calibrated_classifiers_", []):
            est = getattr(cc, "estimator", None)
            if est is not None:
                pipelines.append(est)
    for pipe in pipelines:
        steps = getattr(pipe, "named_steps", {})
        clf = steps.get("classifier")
        if clf is not None and hasattr(clf, "get_params") and "n_jobs" in clf.get_params():
            clf.set_params(n_jobs=1)


def fast_predict_single_proba(
    model_pipe: Any,
    enriched_df: pd.DataFrame,
    raw_df: pd.DataFrame,
) -> float:
    """Compute exact calibrated approval probability avoiding redundant 1-row ColumnTransformer overhead."""
    calibrated_classifiers = getattr(model_pipe, "calibrated_classifiers_", None)
    method = getattr(model_pipe, "method", None)
    if calibrated_classifiers and len(calibrated_classifiers) == 1 and method in {"sigmoid", "isotonic"}:
        cc = calibrated_classifiers[0]
        est = getattr(cc, "estimator", None)
        calibrators = getattr(cc, "calibrators", None)
        steps = getattr(est, "named_steps", {}) if est is not None else {}
        pre = steps.get("preprocessor")
        clf = steps.get("classifier")
        if pre is not None and clf is not None and calibrators and len(calibrators) == 1:
            x_trans = _fast_single_row_transform(pre, enriched_df)
            if x_trans is not None:
                if hasattr(clf, "decision_function"):
                    raw_score = np.asarray(clf.decision_function(x_trans), dtype=float).ravel()
                else:
                    raw_score = np.asarray(clf.predict_proba(x_trans)[:, 1], dtype=float).ravel()
                prob = float(calibrators[0].predict(raw_score)[0])
                return min(max(prob, 0.0), 1.0)

    return float(model_pipe.predict_proba(raw_df)[:, 1][0])


class ModelRegistry:
    """Holds the active serialized model bundle and pre-warmed explainer in memory."""

    def __init__(self, bundle_path: Path = MODEL_BUNDLE_PATH) -> None:
        self.bundle_path = bundle_path
        self.bundle: dict[str, Any] | None = None
        self.tree_explainer: Any | None = None

    def warm_explainer(self) -> None:
        _optimize_single_row_threading(self.bundle)
        self.tree_explainer = build_tree_explainer(self.bundle)
        if self.bundle is not None and self.tree_explainer is not None:
            self.bundle["_cached_tree_explainer"] = self.tree_explainer

    def load(self) -> None:
        if self.bundle_path.exists():
            import joblib

            self.bundle = joblib.load(self.bundle_path)
            self.warm_explainer()


registry = ModelRegistry()
