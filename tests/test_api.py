"""Integration tests for the FastAPI real-time underwriting, auth, override, and monitoring endpoints."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from api import main as api_main
from api.db import db_manager, seed_default_users
from api.registry import registry


class _StubCalibratedModel:
    def predict_proba(self, df):
        probs = []
        for _, row in df.iterrows():
            if row["Credit_Score"] >= 720 and row["DTI_Ratio"] <= 0.35:
                score = 0.85
            elif row["Credit_Score"] >= 640:
                score = 0.56
            else:
                score = 0.25
            probs.append([1.0 - score, score])
        return np.asarray(probs)


class TestCreditWiseAPI(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(self._tmpdir.name) / 'test_creditwise.db').as_posix()}"
        db_manager.configure(db_url)
        db_manager.create_tables()
        with db_manager.SessionLocal() as session:
            seed_default_users(session)

        registry.bundle = {
            "model_version": "test-v2",
            "calibrated_pipeline": _StubCalibratedModel(),
            "explainer_pipeline": None,
            "auto_approve_threshold": 0.72,
            "manual_review_threshold": 0.42,
        }
        self.client = TestClient(api_main.app)

    def tearDown(self):
        db_manager.dispose()
        self._tmpdir.cleanup()

    def _valid_payload(self, **overrides):
        base = {
            "Applicant_Income": 14000.0,
            "Coapplicant_Income": 3500.0,
            "Employment_Status": "Salaried",
            "Age": 32,
            "Dependents": 1,
            "Credit_Score": 760.0,
            "Existing_Loans": 1,
            "DTI_Ratio": 0.24,
            "Savings": 16000.0,
            "Collateral_Value": 35000.0,
            "Loan_Amount": 18000.0,
            "Loan_Term": 48,
            "Loan_Purpose": "Home",
            "Property_Area": "Urban",
            "Education_Level": "Graduate",
            "Employer_Category": "MNC",
        }
        base.update(overrides)
        return base

    def _login(self, email: str, password: str) -> str:
        resp = self.client.post("/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["access_token"]

    def test_health_endpoint(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["model_loaded"])
        self.assertTrue(body["database_connected"])

    def test_unauthenticated_predict_rejected(self):
        resp = self.client.post("/v1/predict", json=self._valid_payload())
        self.assertEqual(resp.status_code, 401)

    def test_predict_audit_override_and_rbac(self):
        underwriter_token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {underwriter_token}"}

        # Borderline profile -> MANUAL_REVIEW
        resp = self.client.post(
            "/v1/predict",
            json=self._valid_payload(Credit_Score=660.0, DTI_Ratio=0.40),
            headers=headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["decision"], "MANUAL_REVIEW")
        self.assertEqual(body["risk_band"], "MEDIUM")
        self.assertIsNotNone(body["ratios"])
        app_id = body["application_id"]

        # Underwriter cannot override decisions
        forbidden = self.client.post(
            f"/v1/applications/{app_id}/override",
            json={"override_decision": "APPROVE", "rationale": "Strong collateral coverage verified."},
            headers=headers,
        )
        self.assertEqual(forbidden.status_code, 403)

        # Senior officer can override
        officer_token = self._login("officer@securetrust.bank", "Officer123!")
        override_resp = self.client.post(
            f"/v1/applications/{app_id}/override",
            json={"override_decision": "APPROVE", "rationale": "Verified bonus statements and collateral."},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        self.assertEqual(override_resp.status_code, 200, override_resp.text)
        self.assertEqual(override_resp.json()["override_decision"], "APPROVE")

        audit_resp = self.client.get("/v1/audit?limit=5", headers=headers)
        self.assertEqual(audit_resp.status_code, 200)
        self.assertEqual(audit_resp.json()["total"], 1)
        self.assertEqual(audit_resp.json()["items"][0]["override"]["override_decision"], "APPROVE")

    def test_api_key_auth_and_batch_predict(self):
        admin_token = self._login("admin@securetrust.bank", "Admin123!")
        key_resp = self.client.post(
            "/v1/auth/api-keys",
            json={"name": "core-banking-gateway", "role": "service"},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(key_resp.status_code, 201, key_resp.text)
        raw_key = key_resp.json()["api_key"]

        batch_resp = self.client.post(
            "/v1/batch-predict",
            json={"applications": [self._valid_payload(), self._valid_payload(Credit_Score=480.0)]},
            headers={"X-API-Key": raw_key},
        )
        self.assertEqual(batch_resp.status_code, 200, batch_resp.text)
        data = batch_resp.json()
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["decisions"][0]["decision"], "AUTO_APPROVE")
        self.assertEqual(data["decisions"][1]["decision"], "AUTO_REJECT")

    def test_invalid_category_rejected_by_pydantic(self):
        underwriter_token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        bad = self._valid_payload()
        bad["Loan_Purpose"] = "Crypto"
        resp = self.client.post(
            "/v1/predict",
            json=bad,
            headers={"Authorization": f"Bearer {underwriter_token}"},
        )
        self.assertEqual(resp.status_code, 422)

    def test_metrics_overview_and_drift_endpoints(self):
        officer_token = self._login("officer@securetrust.bank", "Officer123!")
        headers = {"Authorization": f"Bearer {officer_token}"}

        for score in (750.0, 760.0, 680.0, 660.0, 740.0):
            pred = self.client.post(
                "/v1/predict",
                json=self._valid_payload(Credit_Score=score),
                headers=headers,
            )
            self.assertEqual(pred.status_code, 200)

        overview = self.client.get("/v1/metrics/overview", headers=headers)
        self.assertEqual(overview.status_code, 200, overview.text)
        self.assertEqual(overview.json()["total_predictions"], 5)

        drift_eval = self.client.post("/v1/drift/evaluate?window_size=50", headers=headers)
        self.assertEqual(drift_eval.status_code, 200, drift_eval.text)
        self.assertEqual(drift_eval.json()["sample_count"], 5)

        drift_latest = self.client.get("/v1/drift/latest", headers=headers)
        self.assertEqual(drift_latest.status_code, 200, drift_latest.text)
        self.assertEqual(drift_latest.json()["sample_count"], 5)


if __name__ == "__main__":
    unittest.main()
