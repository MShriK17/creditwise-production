"""Multi-dataset ingestion, validation, and schema harmonization."""

from src.data.adapters import (
    ADAPTER_REGISTRY,
    ConfigurableLoanAdapter,
    DatasetSourceSpec,
    SecureTrustAdapter,
)
from src.data.contracts import SchemaValidationReport, validate_canonical_dataframe

__all__ = [
    "ADAPTER_REGISTRY",
    "ConfigurableLoanAdapter",
    "DatasetSourceSpec",
    "SchemaValidationReport",
    "SecureTrustAdapter",
    "validate_canonical_dataframe",
]
