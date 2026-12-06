---
trigger: always_on
description: Core ML engineering, anti-leakage, fairness, and testing rules for the CreditWise Loan System.
---

# CreditWise Production ML Rules

- Never fit `SimpleImputer`, `StandardScaler`, or `OneHotEncoder` on the full dataset prior to `train_test_split`.
- Always drop rows with missing `Loan_Approved` values before model training; never impute the target column.
- Do not include `Applicant_ID`, `Gender`, or `Marital_Status` in model input features.
- Keep `api/schemas.py` enums synchronized with `src/config.py`.
- After editing any file in `src/` or `api/`, run tests (`pytest -v` or `python -m unittest discover -s tests -v`) and confirm all checks pass before reporting completion.
