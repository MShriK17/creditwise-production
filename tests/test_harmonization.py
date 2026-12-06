"""Unit tests for multi-dataset harmonization, schema contracts, and enum sync."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from api.schemas import LoanApplicationRequest
from src.config import (
    EDUCATION_LEVEL_VALUES,
    EMPLOYER_CATEGORY_VALUES,
    EMPLOYMENT_STATUS_VALUES,
    ID_COLS,
    LOAN_PURPOSE_VALUES,
    PROPERTY_AREA_VALUES,
    PROTECTED_COLS,
    SOURCE_COL,
    TARGET_COL,
)
from src.data.adapters import ConfigurableLoanAdapter, DatasetSourceSpec
from src.data.harmonize import harmonize_sources, load_harmonized_dataset


class TestHarmonizationAndContracts(unittest.TestCase):
    def test_external_adapter_unit_and_target_harmonization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "ext.csv"
            pd.DataFrame(
                [
                    {
                        "id": "EXT-1",
                        "annual_inc": 120000.0,
                        "dti": 28.0,
                        "term_years": 4,
                        "loan_amnt": 24000.0,
                        "fico": 740.0,
                        "purpose": "home_improvement",
                        "emp_type": "Self Employed",
                        "status": "Fully Paid",
                    },
                    {
                        "id": "EXT-2",
                        "annual_inc": 48000.0,
                        "dti": 45.0,
                        "term_years": 3,
                        "loan_amnt": 18000.0,
                        "fico": 610.0,
                        "purpose": "unknown_purpose",
                        "emp_type": "Salaried",
                        "status": None,  # Must be dropped, never imputed
                    },
                ]
            ).to_csv(csv_path, index=False)

            spec = DatasetSourceSpec(
                name="ext_test",
                path=csv_path,
                adapter="configurable",
                income_period="annual",
                dti_scale="percent",
                loan_term_unit="years",
                column_map={
                    "id": "Applicant_ID",
                    "annual_inc": "Applicant_Income",
                    "dti": "DTI_Ratio",
                    "term_years": "Loan_Term",
                    "loan_amnt": "Loan_Amount",
                    "fico": "Credit_Score",
                    "purpose": "Loan_Purpose",
                    "emp_type": "Employment_Status",
                    "status": "Loan_Approved",
                },
                value_maps={
                    "Loan_Purpose": {"home_improvement": "Home"},
                    "Loan_Approved": {"Fully Paid": "Yes", "Charged Off": "No"},
                },
                defaults={"Property_Area": "Urban", "Education_Level": "Graduate", "Employer_Category": "Private"},
            )
            harmonized = ConfigurableLoanAdapter(spec).harmonize()
            self.assertAlmostEqual(float(harmonized.loc[0, "Applicant_Income"]), 10000.0)
            self.assertAlmostEqual(float(harmonized.loc[0, "DTI_Ratio"]), 0.28)
            self.assertEqual(float(harmonized.loc[0, "Loan_Term"]), 48.0)
            self.assertEqual(harmonized.loc[0, "Loan_Purpose"], "Home")
            self.assertEqual(harmonized.loc[0, "Employment_Status"], "Self-employed")
            self.assertTrue(pd.isna(harmonized.loc[1, "Loan_Purpose"]))
            self.assertTrue(pd.isna(harmonized.loc[1, TARGET_COL]))

            df_valid, report = harmonize_sources(specs=[spec], output_path=None)
            self.assertEqual(len(df_valid), 1)
            self.assertEqual(report.dropped_null_targets, 1)

    def test_protected_and_id_columns_excluded_from_X(self):
        X, y, audit_df, _ = load_harmonized_dataset()
        for col in ID_COLS + PROTECTED_COLS + [TARGET_COL, SOURCE_COL]:
            self.assertNotIn(col, X.columns)
        for col in PROTECTED_COLS + ["Property_Area", SOURCE_COL]:
            self.assertIn(col, audit_df.columns)
        self.assertEqual(len(X), len(y))
        self.assertFalse(y.isna().any())

    def test_schema_enums_synchronized_with_config(self):
        fields = LoanApplicationRequest.model_fields
        self.assertEqual(fields["Employment_Status"].annotation.__args__, EMPLOYMENT_STATUS_VALUES)
        self.assertEqual(fields["Loan_Purpose"].annotation.__args__, LOAN_PURPOSE_VALUES)
        self.assertEqual(fields["Property_Area"].annotation.__args__, PROPERTY_AREA_VALUES)
        self.assertEqual(fields["Education_Level"].annotation.__args__, EDUCATION_LEVEL_VALUES)
        self.assertEqual(fields["Employer_Category"].annotation.__args__, EMPLOYER_CATEGORY_VALUES)


if __name__ == "__main__":
    unittest.main()
