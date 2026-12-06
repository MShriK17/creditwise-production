"""Unit tests for statistical data & prediction drift monitoring."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.monitoring.drift import build_reference_profile, evaluate_drift


class TestDriftMonitoring(unittest.TestCase):
    def _sample_df(self, shift: float = 0.0, n: int = 80) -> pd.DataFrame:
        rng = np.random.default_rng(42)
        return pd.DataFrame(
            {
                "Applicant_Income": rng.normal(10000 + shift * 8000, 1500, n).clip(1000),
                "Coapplicant_Income": rng.normal(2500, 600, n).clip(0),
                "Age": rng.integers(22, 60, n),
                "Dependents": rng.integers(0, 4, n),
                "Credit_Score": rng.normal(710 - shift * 140, 40, n).clip(350, 850),
                "Existing_Loans": rng.integers(0, 5, n),
                "DTI_Ratio": rng.uniform(0.15, 0.45, n),
                "Savings": rng.normal(12000, 3000, n).clip(0),
                "Collateral_Value": rng.normal(28000, 5000, n).clip(0),
                "Loan_Amount": rng.normal(20000, 4000, n).clip(1000),
                "Loan_Term": rng.choice([24, 36, 48, 60], size=n),
                "Employment_Status": rng.choice(["Salaried", "Self-employed"], size=n),
                "Loan_Purpose": rng.choice(["Home", "Personal", "Car"], size=n),
                "Property_Area": rng.choice(["Urban", "Semiurban", "Rural"], size=n),
                "Education_Level": rng.choice(["Graduate", "Not Graduate"], size=n),
                "Employer_Category": rng.choice(["Private", "Government", "MNC"], size=n),
            }
        )

    def test_no_drift_vs_strong_drift_detection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ref_path = Path(tmpdir) / "ref.json"
            train_df = self._sample_df(shift=0.0, n=200)
            train_probs = np.linspace(0.1, 0.9, 200)
            build_reference_profile(train_df, train_probs, output_path=ref_path)
            self.assertTrue(ref_path.exists())
            loaded = json.loads(ref_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["sample_size"], 200)

            stable = evaluate_drift(
                self._sample_df(shift=0.0, n=100),
                current_probs=np.linspace(0.12, 0.88, 100),
                reference_profile_path=ref_path,
                save_html=False,
            )
            self.assertFalse(stable["overall_drift_detected"])

            drifted = evaluate_drift(
                self._sample_df(shift=1.5, n=100),
                current_probs=np.full(100, 0.1),
                reference_profile_path=ref_path,
                save_html=False,
            )
            self.assertTrue(drifted["overall_drift_detected"])
            self.assertGreaterEqual(drifted["drifted_features_count"], 2)


if __name__ == "__main__":
    unittest.main()
