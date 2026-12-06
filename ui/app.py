"""Streamlit real-time loan officer underwriting dashboard for CreditWise."""

import os
import requests
import streamlit as st

API_URL = os.getenv("CREDITWISE_API_URL", "http://localhost:8000")

st.set_page_config(page_title="CreditWise Underwriting Portal", layout="wide")
st.title("CreditWise Real-Time Loan Underwriting Portal")
st.caption("SecureTrust Bank — Calibrated ML Risk Scoring + Policy Guardrails + Explainability")

with st.form("loan_application_form"):
    col1, col2, col3 = st.columns(3)
    with col1:
        applicant_income = st.number_input("Applicant Monthly Income", min_value=0.0, value=12000.0, step=500.0)
        coapplicant_income = st.number_input("Co-applicant Monthly Income", min_value=0.0, value=4500.0, step=500.0)
        age = st.number_input("Age", min_value=18, max_value=80, value=34)
        dependents = st.number_input("Dependents", min_value=0, max_value=10, value=1)
        credit_score = st.slider("Credit Score", min_value=300, max_value=900, value=735)
        existing_loans = st.number_input("Existing Loans", min_value=0, max_value=20, value=1)
    with col2:
        dti_ratio = st.slider("DTI Ratio", min_value=0.0, max_value=1.0, value=0.28, step=0.01)
        savings = st.number_input("Savings Balance", min_value=0.0, value=14000.0, step=500.0)
        collateral_value = st.number_input("Collateral Value", min_value=0.0, value=30000.0, step=1000.0)
        loan_amount = st.number_input("Requested Loan Amount", min_value=500.0, value=20000.0, step=1000.0)
        loan_term = st.selectbox("Loan Term (months)", [12, 24, 36, 48, 60, 72, 84], index=3)
    with col3:
        employment_status = st.selectbox("Employment Status", ["Salaried", "Self-employed", "Contract", "Unemployed"])
        employer_category = st.selectbox("Employer Category", ["Private", "Government", "MNC", "Business", "Unemployed"])
        loan_purpose = st.selectbox("Loan Purpose", ["Home", "Personal", "Car", "Business", "Education"])
        property_area = st.selectbox("Property Area", ["Urban", "Semiurban", "Rural"])
        education_level = st.selectbox("Education Level", ["Graduate", "Not Graduate"])

    submitted = st.form_submit_button("Evaluate Application", type="primary")

if submitted:
    payload = {
        "Applicant_Income": applicant_income,
        "Coapplicant_Income": coapplicant_income,
        "Employment_Status": employment_status,
        "Age": int(age),
        "Dependents": int(dependents),
        "Credit_Score": float(credit_score),
        "Existing_Loans": int(existing_loans),
        "DTI_Ratio": float(dti_ratio),
        "Savings": savings,
        "Collateral_Value": collateral_value,
        "Loan_Amount": loan_amount,
        "Loan_Term": int(loan_term),
        "Loan_Purpose": loan_purpose,
        "Property_Area": property_area,
        "Education_Level": education_level,
        "Employer_Category": employer_category,
    }
    try:
        resp = requests.post(f"{API_URL}/v1/predict", json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Decision", data["decision"])
        m2.metric("Approval Probability", f"{data['approval_probability'] * 100:.1f}%")
        m3.metric("Risk Band", data["risk_band"])
        m4.metric("Est. Monthly EMI", f"{data['estimated_monthly_emi']:,.2f}")

        if data["policy_flags"]:
            st.warning("Policy Flags: " + " | ".join(data["policy_flags"]))

        st.subheader("Top Decision Drivers")
        for factor in data["top_reasons"]:
            icon = "+" if factor["direction"] == "positive" else "-"
            st.write(f"**[{icon}] {factor['reason']}** (`{factor['feature']}`, impact `{factor['impact']:+.4f}`)")
        st.caption(f"Application ID: {data['application_id']} | Model: {data['model_version']} | Latency: {data['latency_ms']} ms")
    except Exception as exc:
        st.error(f"Could not reach CreditWise API at {API_URL}: {exc}")
