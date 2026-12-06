"""Multi-dataset ingestion runner and CLI for CreditWise."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from src.config import (
    DATA_PATH,
    HARMONIZED_DATA_PATH,
    ID_COLS,
    PROJECT_ROOT,
    PROTECTED_COLS,
    SOURCE_COL,
    SOURCES_CONFIG_PATH,
    TARGET_COL,
)
from src.data.adapters import ADAPTER_REGISTRY, DatasetSourceSpec
from src.data.contracts import SchemaValidationReport, validate_canonical_dataframe


def load_source_specs(config_path: Path = SOURCES_CONFIG_PATH) -> list[DatasetSourceSpec]:
    """Read dataset source specifications from YAML."""
    if not config_path.exists():
        return [
            DatasetSourceSpec(
                name="securetrust_primary",
                path=DATA_PATH,
                adapter="securetrust",
                enabled=True,
            )
        ]

    payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    raw_sources = payload.get("sources", [])
    return [DatasetSourceSpec.from_dict(item, base_dir=PROJECT_ROOT) for item in raw_sources]


def harmonize_sources(
    specs: list[DatasetSourceSpec] | None = None,
    *,
    config_path: Path = SOURCES_CONFIG_PATH,
    output_path: Path | None = HARMONIZED_DATA_PATH,
    deduplicate: bool = True,
) -> tuple[pd.DataFrame, SchemaValidationReport]:
    """Ingest, harmonize, validate, and optionally persist enabled loan datasets."""
    active_specs = [s for s in (specs if specs is not None else load_source_specs(config_path)) if s.enabled]
    if not active_specs:
        raise ValueError("No enabled dataset sources found for harmonization.")

    frames: list[pd.DataFrame] = []
    for spec in active_specs:
        adapter_cls = ADAPTER_REGISTRY.get(spec.adapter)
        if adapter_cls is None:
            raise ValueError(f"Unknown dataset adapter '{spec.adapter}' for source '{spec.name}'.")
        adapter = adapter_cls(spec)
        harmonized = adapter.harmonize()
        frames.append(harmonized)

    combined = pd.concat(frames, ignore_index=True)
    validated, report = validate_canonical_dataframe(combined, require_target=True)

    if deduplicate and not validated.empty:
        feature_cols = [c for c in validated.columns if c not in ID_COLS + [SOURCE_COL]]
        before_dedup = len(validated)
        validated = validated.drop_duplicates(subset=feature_cols, keep="first").reset_index(drop=True)
        dedup_removed = before_dedup - len(validated)
        if dedup_removed > 0:
            report.row_count = len(validated)
            report.source_counts = {
                str(k): int(v) for k, v in validated[SOURCE_COL].value_counts().to_dict().items()
            }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if output_path.suffix.lower() == ".parquet":
            validated.to_parquet(output_path, index=False)
        else:
            validated.to_csv(output_path, index=False)

    return validated, report


def load_harmonized_dataset(
    csv_path: Path | None = None,
    *,
    config_path: Path = SOURCES_CONFIG_PATH,
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, SchemaValidationReport]:
    """Load harmonized multi-source data, keeping protected/source columns out of X."""
    if csv_path is not None:
        specs = [
            DatasetSourceSpec(
                name=csv_path.stem,
                path=csv_path,
                adapter="securetrust",
                enabled=True,
            )
        ]
        df, report = harmonize_sources(specs=specs, output_path=None, deduplicate=False)
    else:
        df, report = harmonize_sources(config_path=config_path, output_path=HARMONIZED_DATA_PATH, deduplicate=True)

    y = df[TARGET_COL].astype(int)
    audit_cols = [c for c in PROTECTED_COLS + ["Property_Area", SOURCE_COL] if c in df.columns]
    audit_df = df[audit_cols].copy()

    drop_cols = [c for c in ([TARGET_COL] + ID_COLS + PROTECTED_COLS + [SOURCE_COL]) if c in df.columns]
    X = df.drop(columns=drop_cols)
    return X, y, audit_df, report


def main(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="Harmonize configured CreditWise loan datasets.")
    parser.add_argument("--config", type=Path, default=SOURCES_CONFIG_PATH)
    parser.add_argument("--output", type=Path, default=HARMONIZED_DATA_PATH)
    args = parser.parse_args(argv)

    _, report = harmonize_sources(config_path=args.config, output_path=args.output)
    print(
        f"[Harmonize] Exported {report.row_count} labeled rows "
        f"(dropped {report.dropped_null_targets} null targets) -> {args.output}"
    )
    print(f"[Harmonize] Sources: {report.source_counts}")
    return report.to_dict()


if __name__ == "__main__":
    main()
