"""Canonical schema contracts and dataframe validation for CreditWise."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.config import (
    CATEGORICAL_DOMAIN_MAP,
    ID_COLS,
    MODEL_CATEGORICAL_COLS,
    PROTECTED_COLS,
    RAW_NUMERIC_COLS,
    SOURCE_COL,
    TARGET_COL,
)

CANONICAL_COLUMNS: list[str] = (
    ID_COLS
    + RAW_NUMERIC_COLS
    + MODEL_CATEGORICAL_COLS
    + PROTECTED_COLS
    + [SOURCE_COL, TARGET_COL]
)

NUMERIC_BOUNDS: dict[str, tuple[float, float]] = {
    "Applicant_Income": (0.0, 1e8),
    "Coapplicant_Income": (0.0, 1e8),
    "Age": (18.0, 100.0),
    "Dependents": (0.0, 20.0),
    "Credit_Score": (300.0, 900.0),
    "Existing_Loans": (0.0, 50.0),
    "DTI_Ratio": (0.0, 5.0),
    "Savings": (0.0, 1e9),
    "Collateral_Value": (0.0, 1e9),
    "Loan_Amount": (1.0, 1e9),
    "Loan_Term": (1.0, 480.0),
}


@dataclass
class SchemaValidationReport:
    """Summary of canonical dataframe validation checks."""

    row_count: int
    dropped_null_targets: int
    out_of_bounds_coerced: dict[str, int] = field(default_factory=dict)
    unknown_categories_coerced: dict[str, int] = field(default_factory=dict)
    missing_rates: dict[str, float] = field(default_factory=dict)
    source_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "row_count": self.row_count,
            "dropped_null_targets": self.dropped_null_targets,
            "out_of_bounds_coerced": self.out_of_bounds_coerced,
            "unknown_categories_coerced": self.unknown_categories_coerced,
            "missing_rates": self.missing_rates,
            "source_counts": self.source_counts,
        }


def validate_canonical_dataframe(
    df: pd.DataFrame,
    *,
    require_target: bool = True,
) -> tuple[pd.DataFrame, SchemaValidationReport]:
    """Validate and sanitize a harmonized DataFrame without imputing targets or features."""
    out = df.copy()

    for col in CANONICAL_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA

    if SOURCE_COL not in out.columns or out[SOURCE_COL].isna().all():
        out[SOURCE_COL] = "securetrust_primary"

    dropped_null_targets = 0
    if require_target:
        before = len(out)
        out = out.dropna(subset=[TARGET_COL]).copy()
        dropped_null_targets = before - len(out)
        invalid_targets = set(out[TARGET_COL].unique()) - {0, 1}
        if invalid_targets:
            raise ValueError(f"Canonical target column {TARGET_COL} contains non-binary values: {invalid_targets}")
        out[TARGET_COL] = out[TARGET_COL].astype(int)

    out_of_bounds_coerced: dict[str, int] = {}
    for col in RAW_NUMERIC_COLS:
        series = pd.to_numeric(out[col], errors="coerce")
        low, high = NUMERIC_BOUNDS[col]
        oob_mask = series.notna() & ((series < low) | (series > high))
        oob_count = int(oob_mask.sum())
        if oob_count > 0:
            out_of_bounds_coerced[col] = oob_count
            series = series.mask(oob_mask, pd.NA)
        out[col] = series.astype("Float64")

    unknown_categories_coerced: dict[str, int] = {}
    for col, allowed in CATEGORICAL_DOMAIN_MAP.items():
        series = out[col].astype("object")
        non_null = series.notna()
        invalid_mask = non_null & (~series.isin(allowed))
        invalid_count = int(invalid_mask.sum())
        if invalid_count > 0:
            unknown_categories_coerced[col] = invalid_count
            series = series.mask(invalid_mask, pd.NA)
        out[col] = series

    out["Applicant_ID"] = out["Applicant_ID"].astype(str)
    out[SOURCE_COL] = out[SOURCE_COL].astype(str)

    ordered_cols = [c for c in CANONICAL_COLUMNS if require_target or c != TARGET_COL]
    out = out[ordered_cols].reset_index(drop=True)

    missing_rates = {
        col: round(float(out[col].isna().mean()), 4)
        for col in RAW_NUMERIC_COLS + MODEL_CATEGORICAL_COLS + PROTECTED_COLS
    }
    source_counts = {str(k): int(v) for k, v in out[SOURCE_COL].value_counts().to_dict().items()}

    report = SchemaValidationReport(
        row_count=len(out),
        dropped_null_targets=dropped_null_targets,
        out_of_bounds_coerced=out_of_bounds_coerced,
        unknown_categories_coerced=unknown_categories_coerced,
        missing_rates=missing_rates,
        source_counts=source_counts,
    )
    return out, report
