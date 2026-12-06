"""Tests for cached SHAP explainer latency, sigmoid calibration, counterfactuals, smart CSV, and admin auth."""

import statistics
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from api import main as api_main
from api.db import db_manager, seed_default_users
from api.registry import ModelRegistry, fast_predict_single_proba, registry
from src.config import MODEL_BUNDLE_PATH
from src.explain import _fast_single_row_transform, explain_single_prediction
from src.features import add_banking_features


class TestProductionHardening(unittest.TestCase):
    _loaded_bundle = None
    _loaded_explainer = None

    @classmethod
    def setUpClass(cls):
        if MODEL_BUNDLE_PATH.exists():
            real_reg = ModelRegistry(MODEL_BUNDLE_PATH)
            real_reg.load()
            cls._loaded_bundle = real_reg.bundle
            cls._loaded_explainer = real_reg.tree_explainer

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(self._tmpdir.name) / 'hardening_test.db').as_posix()}"
        db_manager.configure(db_url)
        db_manager.create_tables()
        with db_manager.SessionLocal() as session:
            seed_default_users(session)

        registry.bundle = self._loaded_bundle
        registry.tree_explainer = self._loaded_explainer
        self.client = TestClient(api_main.app)

    def tearDown(self):
        db_manager.dispose()
        self._tmpdir.cleanup()

    def _login(self, email: str, password: str) -> str:
        resp = self.client.post("/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["access_token"]

    def _sample_payload(self, **overrides):
        base = {
            "Applicant_Income": 14500.0,
            "Coapplicant_Income": 4500.0,
            "Employment_Status": "Salaried",
            "Age": 34,
            "Dependents": 1,
            "Credit_Score": 765.0,
            "Existing_Loans": 1,
            "DTI_Ratio": 0.22,
            "Savings": 18500.0,
            "Collateral_Value": 40000.0,
            "Loan_Amount": 18000.0,
            "Loan_Term": 48,
            "Loan_Purpose": "Home",
            "Property_Area": "Urban",
            "Education_Level": "Graduate",
            "Employer_Category": "MNC",
        }
        base.update(overrides)
        return base

    def _borderline_payload(self):
        return self._sample_payload(
            Applicant_Income=19461.0,
            Coapplicant_Income=9771.0,
            Employment_Status="Contract",
            Age=37,
            Dependents=0,
            Credit_Score=743.0,
            Existing_Loans=1,
            DTI_Ratio=0.35,
            Savings=3573.0,
            Collateral_Value=24795.0,
            Loan_Amount=33576.0,
            Loan_Term=72,
            Loan_Purpose="Car",
            Property_Area="Urban",
            Education_Level="Graduate",
            Employer_Category="Private",
        )

    def test_cached_shap_explainer_and_low_latency(self):
        self.assertIsNotNone(registry.bundle, "Expected trained model_bundle.joblib")
        self.assertIsNotNone(registry.tree_explainer, "Expected pre-warmed TreeExplainer")

        raw_df = pd.DataFrame([self._sample_payload()])
        pre = registry.bundle["explainer_pipeline"].named_steps["preprocessor"]
        feat_df = add_banking_features(raw_df)
        fast_xt = _fast_single_row_transform(pre, feat_df)
        self.assertIsNotNone(fast_xt)
        self.assertTrue(
            pd.DataFrame(fast_xt).sub(pd.DataFrame(pre.transform(feat_df))).abs().max().max() < 1e-9
        )
        fast_p = fast_predict_single_proba(registry.bundle["calibrated_pipeline"], feat_df, raw_df)
        full_p = float(registry.bundle["calibrated_pipeline"].predict_proba(raw_df)[:, 1][0])
        self.assertAlmostEqual(fast_p, full_p, places=9)

        with patch("shap.TreeExplainer", side_effect=AssertionError("TreeExplainer should be cached!")):
            reasons = explain_single_prediction(
                registry.bundle,
                raw_df,
                top_k=3,
                cached_explainer=registry.tree_explainer,
            )
        self.assertEqual(len(reasons), 3)

        token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {token}"}
        # Warm up 2 requests before measuring median steady-state inference latency
        for _ in range(2):
            self.client.post("/v1/predict", json=self._sample_payload(), headers=headers)
        latencies = []
        for _ in range(5):
            r = self.client.post("/v1/predict", json=self._sample_payload(), headers=headers)
            self.assertEqual(r.status_code, 200)
            latencies.append(r.json()["latency_ms"])
        self.assertLess(statistics.median(latencies), 50.0, f"Median latency too high: {latencies}")

    def test_sigmoid_calibration_smooth_probabilities(self):
        self.assertIsNotNone(registry.bundle)
        calibrated = registry.bundle["calibrated_pipeline"]
        self.assertEqual(calibrated.method, "sigmoid")

        token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {token}"}
        resp_mid = self.client.post("/v1/predict", json=self._borderline_payload(), headers=headers)
        self.assertEqual(resp_mid.status_code, 200)
        mid_body = resp_mid.json()
        self.assertEqual(mid_body["decision"], "MANUAL_REVIEW")
        self.assertGreater(mid_body["approval_probability"], 0.10)
        self.assertLess(mid_body["approval_probability"], 0.90)

        resp_prime = self.client.post("/v1/predict", json=self._sample_payload(), headers=headers)
        self.assertEqual(resp_prime.status_code, 200)
        self.assertLess(resp_prime.json()["approval_probability"], 1.0)

    def test_counterfactual_path_to_approval(self):
        token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {token}"}
        resp = self.client.post("/v1/counterfactual", json=self._borderline_payload(), headers=headers)
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertFalse(body["already_approved"])
        self.assertGreaterEqual(len(body["changes"]), 1)
        self.assertLessEqual(len(body["changes"]), 4)
        self.assertGreater(body["projected_probability"], body["current_probability"])

        # Hard-reject profile must search beyond policy floor (520 / 0.65) to reach MANUAL_REVIEW or AUTO_APPROVE
        reject_profile = self._sample_payload(
            Applicant_Income=3100.0,
            Coapplicant_Income=0.0,
            Employment_Status="Contract",
            Age=23,
            Dependents=2,
            Credit_Score=495.0,
            Existing_Loans=4,
            DTI_Ratio=0.69,
            Savings=600.0,
            Collateral_Value=4000.0,
            Loan_Amount=26000.0,
            Loan_Term=72,
            Loan_Purpose="Personal",
            Property_Area="Rural",
            Education_Level="Not Graduate",
            Employer_Category="Private",
        )
        cf_reject = self.client.post("/v1/counterfactual", json=reject_profile, headers=headers)
        self.assertEqual(cf_reject.status_code, 200, cf_reject.text)
        cf_body = cf_reject.json()
        self.assertEqual(cf_body["current_decision"], "AUTO_REJECT")
        self.assertIn(cf_body["projected_decision"], {"MANUAL_REVIEW", "AUTO_APPROVE"})

    def test_batch_missing_value_imputation_and_audit_pagination(self):
        token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {token}"}

        # Missing non-core fields imputed by trained pipeline when impute_missing=True
        sparse_csv = "\n".join(
            [
                "Applicant_Income,Coapplicant_Income,Employment_Status,Age,Dependents,Credit_Score,Existing_Loans,DTI_Ratio,Savings,Collateral_Value,Loan_Amount,Loan_Term,Loan_Purpose,Property_Area,Education_Level,Employer_Category",
                "14500,,Salaried,,1,765,,0.22,,,18000,,,,Graduate,",
                "12000,2000,Salaried,34,1,750,1,0.25,10000,30000,15000,48,Home,Urban,Graduate,MNC",
                "11000,1000,Salaried,35,0,,1,0.25,10000,30000,15000,48,Home,Urban,Graduate,MNC",  # missing core Credit_Score -> skipped
            ]
        ).encode("utf-8")

        resp = self.client.post(
            "/v1/batch-predict/csv?impute_missing=true",
            files={"file": ("sparse.csv", sparse_csv, "text/csv")},
            headers=headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["total_rows"], 3)
        self.assertEqual(data["processed_count"], 2)
        self.assertEqual(data["skipped_count"], 1)
        self.assertIn("Age", data["decisions"][0]["imputed_fields"])
        self.assertIn("Savings", data["decisions"][0]["imputed_fields"])
        self.assertEqual(data["decisions"][1]["imputed_fields"], [])

        # Strict mode rejects sparse row
        strict_resp = self.client.post(
            "/v1/batch-predict/csv?impute_missing=false",
            files={"file": ("sparse.csv", sparse_csv, "text/csv")},
            headers=headers,
        )
        self.assertEqual(strict_resp.status_code, 200)
        self.assertEqual(strict_resp.json()["processed_count"], 1)
        self.assertEqual(strict_resp.json()["skipped_count"], 2)

        # Audit pagination & search
        first_app_id = data["decisions"][0]["application_id"]
        page_resp = self.client.get("/v1/audit?page=1&page_size=1", headers=headers)
        self.assertEqual(page_resp.status_code, 200)
        page_body = page_resp.json()
        self.assertEqual(page_body["page"], 1)
        self.assertEqual(page_body["page_size"], 1)
        self.assertEqual(page_body["total"], 3)
        self.assertEqual(page_body["total_pages"], 3)
        self.assertEqual(len(page_body["items"]), 1)

        search_resp = self.client.get(f"/v1/audit?search={first_app_id}", headers=headers)
        self.assertEqual(search_resp.status_code, 200)
        self.assertEqual(search_resp.json()["total"], 1)
        self.assertEqual(search_resp.json()["items"][0]["application_id"], first_app_id)

    def test_neon_database_url_and_cors_origins_parsing(self):
        import os

        from api.db import normalize_database_url
        from api.settings import APISettings

        self.assertEqual(
            normalize_database_url("postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require"),
            "postgresql+psycopg://user:pass@ep-cool.neon.tech/neondb?sslmode=require",
        )
        self.assertEqual(
            normalize_database_url("postgresql://user:pass@host:5432/db"),
            "postgresql+psycopg://user:pass@host:5432/db",
        )
        with patch.dict(
            os.environ,
            {
                "CORS_ORIGINS": " http://localhost:3000 , https://creditwise-app.vercel.app/ , ",
                "CREDITWISE_ENV": "development",
            },
        ):
            cfg = APISettings.from_env()
            self.assertEqual(
                cfg.allowed_origins,
                ["http://localhost:3000", "https://creditwise-app.vercel.app"],
            )

    def test_smart_csv_strips_protected_columns_and_caps_errors(self):
        token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        headers = {"Authorization": f"Bearer {token}"}

        header = (
            "Applicant_ID,Gender,Marital_Status,Loan_Approved,"
            "Applicant_Income,Coapplicant_Income,Employment_Status,Age,Dependents,"
            "Credit_Score,Existing_Loans,DTI_Ratio,Savings,Collateral_Value,"
            "Loan_Amount,Loan_Term,Loan_Purpose,Property_Area,Education_Level,Employer_Category"
        )
        valid_row = "101,Female,Married,Yes,14500,4500,Salaried,34,1,765,1,0.22,18500,40000,18000,48,Home,Urban,Graduate,MNC"
        bad_rows = [
            f"{200 + i},Male,Single,No,5000,0,Salaried,30,0,700,1,0.2,5000,10000,10000,36,Crypto,Urban,Graduate,Private"
            for i in range(7)
        ]
        csv_content = "\n".join([header, valid_row, *bad_rows]).encode("utf-8")

        resp = self.client.post(
            "/v1/batch-predict/csv",
            files={"file": ("applicants.csv", csv_content, "text/csv")},
            headers=headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["total_rows"], 8)
        self.assertEqual(data["processed_count"], 1)
        self.assertEqual(data["skipped_count"], 7)
        self.assertEqual(len(data["validation_errors"]), 5)
        self.assertEqual(
            set(data["stripped_columns"]),
            {"Applicant_ID", "Gender", "Marital_Status", "Loan_Approved"},
        )

    def test_admin_users_crud_and_rbac(self):
        underwriter_token = self._login("underwriter@securetrust.bank", "Underwriter123!")
        forbidden = self.client.get(
            "/v1/admin/users",
            headers={"Authorization": f"Bearer {underwriter_token}"},
        )
        self.assertEqual(forbidden.status_code, 403)

        admin_token = self._login("admin@securetrust.bank", "Admin123!")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}
        created = self.client.post(
            "/v1/admin/users",
            json={
                "email": "analyst@securetrust.bank",
                "full_name": "Risk Analyst",
                "password": "StrongPassword99!",
                "role": "senior_officer",
            },
            headers=admin_headers,
        )
        self.assertEqual(created.status_code, 201, created.text)
        user_id = created.json()["id"]

        # New DB-backed user can authenticate
        analyst_token = self._login("analyst@securetrust.bank", "StrongPassword99!")
        self.assertTrue(len(analyst_token) > 20)

        # Admin can list and deactivate user
        listed = self.client.get("/v1/admin/users", headers=admin_headers)
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(len(listed.json()), 4)

        deactivated = self.client.patch(
            f"/v1/admin/users/{user_id}",
            json={"is_active": False},
            headers=admin_headers,
        )
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.json()["is_active"])

        # Deactivated user cannot log in
        login_fail = self.client.post(
            "/v1/auth/login",
            json={"email": "analyst@securetrust.bank", "password": "StrongPassword99!"},
        )
        self.assertEqual(login_fail.status_code, 403)

    def test_self_registration_and_me_endpoint(self):
        reg_resp = self.client.post(
            "/v1/auth/register",
            json={
                "email": "new.officer@securetrust.bank",
                "full_name": "New Underwriter",
                "password": "SecurePass2026!",
            },
        )
        self.assertEqual(reg_resp.status_code, 201, reg_resp.text)
        body = reg_resp.json()
        self.assertEqual(body["user"]["role"], "underwriter")
        token = body["access_token"]

        me_resp = self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.json()["email"], "new.officer@securetrust.bank")

        dup_resp = self.client.post(
            "/v1/auth/register",
            json={
                "email": "new.officer@securetrust.bank",
                "full_name": "Duplicate",
                "password": "SecurePass2026!",
            },
        )
        self.assertEqual(dup_resp.status_code, 409)


if __name__ == "__main__":
    unittest.main()
