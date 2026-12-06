"""Unit tests for banking feature engineering and deterministic policy guardrails."""

import unittest

import pandas as pd

from api.rules import evaluate_policy_rules, route_decision
from api.schemas import LoanApplicationRequest
from src.features import add_banking_features


class TestFeaturesAndRules(unittest.TestCase):
    def _sample_request(self, **overrides) -> LoanApplicationRequest:
        base = {
            "Applicant_Income": 12000.0,
            "Coapplicant_Income": 4000.0,
            "Employment_Status": "Salaried",
            "Age": 34,
            "Dependents": 1,
            "Credit_Score": 745.0,
            "Existing_Loans": 1,
            "DTI_Ratio": 0.25,
            "Savings": 15000.0,
            "Collateral_Value": 32000.0,
            "Loan_Amount": 20000.0,
            "Loan_Term": 48,
            "Loan_Purpose": "Home",
            "Property_Area": "Urban",
            "Education_Level": "Graduate",
            "Employer_Category": "MNC",
        }
        base.update(overrides)
        return LoanApplicationRequest(**base)

    def test_banking_feature_engineering_ratios(self):
        df = pd.DataFrame([self._sample_request().model_dump()])
        enriched = add_banking_features(df)
        self.assertEqual(enriched["Total_Income"].iloc[0], 16000.0)
        self.assertAlmostEqual(enriched["Loan_to_Income"].iloc[0], 20000.0 / (16000.0 * 12.0), places=5)
        self.assertAlmostEqual(enriched["Loan_to_Collateral"].iloc[0], 20000.0 / 32000.0, places=5)
        self.assertGreater(enriched["Estimated_Monthly_EMI"].iloc[0], 450.0)
        self.assertLess(enriched["EMI_to_Income"].iloc[0], 0.05)

    def test_hard_reject_on_low_credit_score(self):
        app = self._sample_request(Credit_Score=480.0)
        flags, hard_reject = evaluate_policy_rules(app)
        self.assertTrue(hard_reject)
        self.assertTrue(any("Credit score" in f for f in flags))

        decision, band = route_decision(0.95, 0.72, 0.42, flags, hard_reject)
        self.assertEqual(decision, "AUTO_REJECT")
        self.assertEqual(band, "HIGH")

    def test_three_tier_routing(self):
        self.assertEqual(route_decision(0.82, 0.72, 0.42, [], False), ("AUTO_APPROVE", "LOW"))
        self.assertEqual(route_decision(0.58, 0.72, 0.42, [], False), ("MANUAL_REVIEW", "MEDIUM"))
        self.assertEqual(route_decision(0.22, 0.72, 0.42, [], False), ("AUTO_REJECT", "HIGH"))


if __name__ == "__main__":
    unittest.main()
