"""Pluggable dataset adapters normalizing heterogeneous loan schemas into CreditWise canonical form."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import (
    CATEGORICAL_DOMAIN_MAP,
    PROJECT_ROOT,
    RAW_NUMERIC_COLS,
    SOURCE_COL,
    TARGET_COL,
)
from src.data.contracts import CANONICAL_COLUMNS

POSITIVE_TARGET_TOKENS = {"yes", "y", "1", "1.0", "true", "approved", "fully paid", "current", "pass"}
NEGATIVE_TARGET_TOKENS = {"no", "n", "0", "0.0", "false", "rejected", "charged off", "default", "fail"}


@dataclass
class DatasetSourceSpec:
    """Configuration describing an input loan dataset and its harmonization rules."""

    name: str
    path: Path
    adapter: str = "configurable"
    enabled: bool = True
    income_period: str = "monthly"  # "monthly" | "annual"
    dti_scale: str = "ratio"  # "ratio" | "percent"
    loan_term_unit: str = "months"  # "months" | "years"
    currency_multiplier: float = 1.0
    column_map: dict[str, str] = field(default_factory=dict)
    value_maps: dict[str, dict[str, Any]] = field(default_factory=dict)
    defaults: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], base_dir: Path = PROJECT_ROOT) -> "DatasetSourceSpec":
        raw_path = Path(raw["path"])
        resolved_path = raw_path if raw_path.is_absolute() else (base_dir / raw_path)
        return cls(
            name=str(raw["name"]),
            path=resolved_path,
            adapter=str(raw.get("adapter", "configurable")),
            enabled=bool(raw.get("enabled", True)),
            income_period=str(raw.get("income_period", "monthly")),
            dti_scale=str(raw.get("dti_scale", "ratio")),
            loan_term_unit=str(raw.get("loan_term_unit", "months")),
            currency_multiplier=float(raw.get("currency_multiplier", 1.0)),
            column_map={str(k): str(v) for k, v in raw.get("column_map", {}).items()},
            value_maps={str(k): dict(v) for k, v in raw.get("value_maps", {}).items()},
            defaults=dict(raw.get("defaults", {})),
        )


def _normalize_target_series(series: pd.Series) -> pd.Series:
    """Map heterogeneous binary target tokens to {0, 1} while preserving nulls."""

    def _map_val(val: Any) -> float | None:
        if pd.isna(val):
            return None
        token = str(val).strip().lower()
        if token in POSITIVE_TARGET_TOKENS:
            return 1.0
        if token in NEGATIVE_TARGET_TOKENS:
            return 0.0
        return None

    return series.map(_map_val)


def _normalize_category_series(series: pd.Series, allowed: tuple[str, ...]) -> pd.Series:
    """Case-insensitive canonical category matcher; unseen tokens become NA."""
    lookup = {item.lower(): item for item in allowed}
    lookup.update(
        {
            "self employed": "Self-employed",
            "self_employed": "Self-employed",
            "semi-urban": "Semiurban",
            "semi urban": "Semiurban",
            "not_graduate": "Not Graduate",
            "non-graduate": "Not Graduate",
            "m": "Male",
            "f": "Female",
        }
    )

    def _match(val: Any) -> Any:
        if pd.isna(val):
            return pd.NA
        token = str(val).strip()
        if not token:
            return pd.NA
        return lookup.get(token.lower(), pd.NA)

    return series.map(_match)


class BaseDatasetAdapter:
    """Base adapter transforming raw tabular files into the canonical CreditWise schema."""

    def __init__(self, spec: DatasetSourceSpec) -> None:
        self.spec = spec

    def load_raw(self) -> pd.DataFrame:
        if not self.spec.path.exists():
            raise FileNotFoundError(f"Dataset source '{self.spec.name}' not found at {self.spec.path}")
        if self.spec.path.suffix.lower() in {".parquet", ".pq"}:
            return pd.read_parquet(self.spec.path)
        return pd.read_csv(self.spec.path)

    def harmonize(self, df: pd.DataFrame | None = None) -> pd.DataFrame:
        raw_df = self.load_raw() if df is None else df.copy()

        if self.spec.column_map:
            rename_map = {k: v for k, v in self.spec.column_map.items() if k in raw_df.columns}
            raw_df = raw_df.rename(columns=rename_map)

        for col, mapping in self.spec.value_maps.items():
            if col in raw_df.columns:
                normalized_map = {str(k).strip().lower(): v for k, v in mapping.items()}
                raw_df[col] = raw_df[col].map(
                    lambda val, m=normalized_map: val if pd.isna(val) else m.get(str(val).strip().lower(), val)
                )

        for col, default_val in self.spec.defaults.items():
            if col not in raw_df.columns:
                raw_df[col] = default_val
            else:
                raw_df[col] = raw_df[col].fillna(default_val)

        out = pd.DataFrame(index=raw_df.index)
        for col in CANONICAL_COLUMNS:
            if col in raw_df.columns:
                out[col] = raw_df[col]
            else:
                out[col] = pd.NA

        # Apply unit harmonizations
        for col in ("Applicant_Income", "Coapplicant_Income", "Savings", "Collateral_Value", "Loan_Amount"):
            out[col] = pd.to_numeric(out[col], errors="coerce") * self.spec.currency_multiplier

        if self.spec.income_period == "annual":
            out["Applicant_Income"] = out["Applicant_Income"] / 12.0
            out["Coapplicant_Income"] = out["Coapplicant_Income"] / 12.0

        out["DTI_Ratio"] = pd.to_numeric(out["DTI_Ratio"], errors="coerce")
        if self.spec.dti_scale == "percent":
            out["DTI_Ratio"] = out["DTI_Ratio"] / 100.0

        out["Loan_Term"] = pd.to_numeric(out["Loan_Term"], errors="coerce")
        if self.spec.loan_term_unit == "years":
            out["Loan_Term"] = out["Loan_Term"] * 12.0

        for col in RAW_NUMERIC_COLS:
            out[col] = pd.to_numeric(out[col], errors="coerce")

        for col, allowed in CATEGORICAL_DOMAIN_MAP.items():
            out[col] = _normalize_category_series(out[col], allowed)

        if TARGET_COL in out.columns:
            out[TARGET_COL] = _normalize_target_series(out[TARGET_COL])

        if "Applicant_ID" in out.columns:
            ids = out["Applicant_ID"].astype("object")
            missing_id = ids.isna() | (ids.astype(str).str.strip() == "") | (ids.astype(str) == "nan")
            fallback_ids = pd.Series([f"row-{i}" for i in range(len(out))], index=out.index)
            ids = ids.where(~missing_id, fallback_ids).astype(str)
            out["Applicant_ID"] = f"{self.spec.name}:" + ids

        out[SOURCE_COL] = self.spec.name
        return out


class SecureTrustAdapter(BaseDatasetAdapter):
    """Adapter for SecureTrust Bank's native loan_approval_data.csv."""


class ConfigurableLoanAdapter(BaseDatasetAdapter):
    """YAML-configured adapter for external loan datasets."""


ADAPTER_REGISTRY: dict[str, type[BaseDatasetAdapter]] = {
    "securetrust": SecureTrustAdapter,
    "configurable": ConfigurableLoanAdapter,
}
