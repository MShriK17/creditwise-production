"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileDown,
  Sliders,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import {
  Bar,
  BarChart,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import { DecisionBadge, RiskBandBadge } from "@/components/DecisionBadge";
import { fetchCounterfactual, predictLoan } from "@/lib/api";
import { useCurrency } from "@/lib/currency";
import { downloadDecisionMemoPdf } from "@/lib/pdfMemo";
import {
  EDUCATION_LEVEL_OPTIONS,
  EMPLOYER_CATEGORY_OPTIONS,
  EMPLOYMENT_STATUS_OPTIONS,
  LOAN_PURPOSE_OPTIONS,
  PROPERTY_AREA_OPTIONS,
  type CounterfactualResponse,
  type LoanApplicationPayload,
  type LoanDecisionResponse,
} from "@/lib/types";

const PRESETS: Record<string, LoanApplicationPayload> = {
  prime: {
    Applicant_Income: 14500,
    Coapplicant_Income: 4500,
    Employment_Status: "Salaried",
    Age: 34,
    Dependents: 1,
    Credit_Score: 765,
    Existing_Loans: 1,
    DTI_Ratio: 0.22,
    Savings: 18500,
    Collateral_Value: 40000,
    Loan_Amount: 18000,
    Loan_Term: 48,
    Loan_Purpose: "Home",
    Property_Area: "Urban",
    Education_Level: "Graduate",
    Employer_Category: "MNC",
  },
  review: {
    Applicant_Income: 19461,
    Coapplicant_Income: 9771,
    Employment_Status: "Contract",
    Age: 37,
    Dependents: 0,
    Credit_Score: 743,
    Existing_Loans: 1,
    DTI_Ratio: 0.35,
    Savings: 3573,
    Collateral_Value: 24795,
    Loan_Amount: 33576,
    Loan_Term: 72,
    Loan_Purpose: "Car",
    Property_Area: "Urban",
    Education_Level: "Graduate",
    Employer_Category: "Private",
  },
  reject: {
    Applicant_Income: 3100,
    Coapplicant_Income: 0,
    Employment_Status: "Contract",
    Age: 23,
    Dependents: 2,
    Credit_Score: 495,
    Existing_Loans: 4,
    DTI_Ratio: 0.69,
    Savings: 600,
    Collateral_Value: 4000,
    Loan_Amount: 26000,
    Loan_Term: 72,
    Loan_Purpose: "Personal",
    Property_Area: "Rural",
    Education_Level: "Not Graduate",
    Employer_Category: "Private",
  },
};

const MONETARY_FEATURES = new Set([
  "Loan_Amount",
  "Savings",
  "Collateral_Value",
  "Applicant_Income",
  "Coapplicant_Income",
]);

export default function UnderwriteWorkbenchPage() {
  const router = useRouter();
  const { symbol, formatMoney } = useCurrency();
  const [form, setForm] = useState<LoanApplicationPayload>(PRESETS.prime);
  const [result, setResult] = useState<LoanDecisionResponse | null>(null);
  const [baselineResult, setBaselineResult] =
    useState<LoanDecisionResponse | null>(null);
  const [counterfactual, setCounterfactual] =
    useState<CounterfactualResponse | null>(null);
  const [whatIfMode, setWhatIfMode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const whatIfTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const evaluateApplication = useCallback(
    async (payload: LoanApplicationPayload, isWhatIf = false) => {
      setError(null);
      setSubmitting(true);
      try {
        const decision = await predictLoan(payload);
        setResult(decision);
        if (!isWhatIf) {
          setBaselineResult(decision);
        }
        if (decision.decision !== "AUTO_APPROVE") {
          const cf = await fetchCounterfactual(payload);
          setCounterfactual(cf);
        } else {
          setCounterfactual(null);
        }
      } catch (err) {
        if (err instanceof Error && err.message === "SESSION_EXPIRED") {
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Prediction failed");
      } finally {
        setSubmitting(false);
      }
    },
    [router]
  );

  useEffect(() => {
    if (!whatIfMode) return;
    if (whatIfTimerRef.current) clearTimeout(whatIfTimerRef.current);
    whatIfTimerRef.current = setTimeout(() => {
      evaluateApplication(form, true);
    }, 320);
    return () => {
      if (whatIfTimerRef.current) clearTimeout(whatIfTimerRef.current);
    };
  }, [form, whatIfMode, evaluateApplication]);

  const updateNum = (field: keyof LoanApplicationPayload, value: string) => {
    const parsed = Number(value);
    setForm((prev) => ({
      ...prev,
      [field]: Number.isFinite(parsed) ? parsed : 0,
    }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await evaluateApplication(form, false);
  };

  const applyCounterfactualPath = () => {
    if (!counterfactual || counterfactual.changes.length === 0) return;
    setBaselineResult((prev) => prev || result);
    setForm((prev) => {
      const next = { ...prev };
      for (const ch of counterfactual.changes) {
        (next as Record<string, unknown>)[ch.feature] = ch.suggested_value;
      }
      return next;
    });
    setWhatIfMode(true);
  };

  const formatChangeValue = (feature: string, value: number) => {
    if (MONETARY_FEATURES.has(feature)) return formatMoney(value);
    if (feature === "DTI_Ratio") return `${(value * 100).toFixed(0)}%`;
    if (feature === "Loan_Term") return `${value} mo`;
    return String(value);
  };

  const shapChartData =
    result?.top_reasons.map((r) => ({
      name: r.feature.replaceAll("_", " "),
      impact: r.impact,
      reason: r.reason,
      positive: r.direction === "positive",
    })) || [];

  const shapMin = Math.min(0, ...shapChartData.map((d) => d.impact));
  const shapMax = Math.max(0, ...shapChartData.map((d) => d.impact));
  const shapDomain: [number, number] = [
    Number((shapMin - 0.05).toFixed(2)),
    Number((shapMax + 0.05).toFixed(2)),
  ];

  const probDelta =
    whatIfMode && baselineResult && result
      ? result.approval_probability - baselineResult.approval_probability
      : null;

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Real-Time Loan Underwriting Workbench
          </h1>
          <p className="text-sm text-slate-500">
            Platt-calibrated LightGBM risk scoring, bank policy guardrails, SHAP
            attribution, and interactive Path-to-Approval simulation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setWhatIfMode((prev) => {
                const next = !prev;
                if (next && result && !baselineResult) {
                  setBaselineResult(result);
                }
                return next;
              });
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
              whatIfMode
                ? "border-indigo-600 bg-indigo-600 text-white"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <Sliders className="h-3.5 w-3.5" />
            Live What-If: {whatIfMode ? "ON" : "OFF"}
          </button>

          <span className="ml-1 text-xs font-medium text-slate-500">
            Presets:
          </span>
          <button
            type="button"
            onClick={() => setForm(PRESETS.prime)}
            className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100"
          >
            Prime Home
          </button>
          <button
            type="button"
            onClick={() => setForm(PRESETS.review)}
            className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
          >
            Borderline Review
          </button>
          <button
            type="button"
            onClick={() => setForm(PRESETS.reject)}
            className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            Policy Reject
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-7"
        >
          <div>
            <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
              Applicant & Household Income
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label={`Applicant Monthly Income (${symbol})`}>
                <input
                  type="number"
                  min={0}
                  step={100}
                  value={form.Applicant_Income}
                  onChange={(e) => updateNum("Applicant_Income", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label={`Co-applicant Monthly Income (${symbol})`}>
                <input
                  type="number"
                  min={0}
                  step={100}
                  value={form.Coapplicant_Income}
                  onChange={(e) =>
                    updateNum("Coapplicant_Income", e.target.value)
                  }
                  className={INPUT_CLS}
                />
              </Field>
              <Field label="Age (years)">
                <input
                  type="number"
                  min={18}
                  max={80}
                  value={form.Age}
                  onChange={(e) => updateNum("Age", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label="Dependents">
                <input
                  type="number"
                  min={0}
                  max={10}
                  value={form.Dependents}
                  onChange={(e) => updateNum("Dependents", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label="Employment Status">
                <select
                  value={form.Employment_Status}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      Employment_Status:
                        e.target.value as LoanApplicationPayload["Employment_Status"],
                    }))
                  }
                  className={INPUT_CLS}
                >
                  {EMPLOYMENT_STATUS_OPTIONS.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Employer Category">
                <select
                  value={form.Employer_Category}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      Employer_Category:
                        e.target.value as LoanApplicationPayload["Employer_Category"],
                    }))
                  }
                  className={INPUT_CLS}
                >
                  {EMPLOYER_CATEGORY_OPTIONS.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-4">
            <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
              Credit Bureau & Liquidity
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label={`Credit Score (${form.Credit_Score})`}>
                <input
                  type="range"
                  min={300}
                  max={900}
                  value={form.Credit_Score}
                  onChange={(e) => updateNum("Credit_Score", e.target.value)}
                  className="mt-2 w-full accent-slate-900"
                />
              </Field>
              <Field label={`DTI Ratio (${(form.DTI_Ratio * 100).toFixed(0)}%)`}>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.01}
                  value={form.DTI_Ratio}
                  onChange={(e) => updateNum("DTI_Ratio", e.target.value)}
                  className="mt-2 w-full accent-slate-900"
                />
              </Field>
              <Field label="Existing Loans">
                <input
                  type="number"
                  min={0}
                  max={20}
                  value={form.Existing_Loans}
                  onChange={(e) => updateNum("Existing_Loans", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label={`Liquid Savings (${symbol})`}>
                <input
                  type="number"
                  min={0}
                  step={500}
                  value={form.Savings}
                  onChange={(e) => updateNum("Savings", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-4">
            <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
              Facility Structure & Geography
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <Field label={`Loan Amount (${symbol})`}>
                <input
                  type="number"
                  min={100}
                  step={500}
                  value={form.Loan_Amount}
                  onChange={(e) => updateNum("Loan_Amount", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label={`Collateral Value (${symbol})`}>
                <input
                  type="number"
                  min={0}
                  step={500}
                  value={form.Collateral_Value}
                  onChange={(e) => updateNum("Collateral_Value", e.target.value)}
                  className={INPUT_CLS}
                />
              </Field>
              <Field label="Term (Months)">
                <select
                  value={form.Loan_Term}
                  onChange={(e) => updateNum("Loan_Term", e.target.value)}
                  className={INPUT_CLS}
                >
                  {[12, 24, 36, 48, 60, 72, 84, 120].map((m) => (
                    <option key={m} value={m}>
                      {m} months
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Loan Purpose">
                <select
                  value={form.Loan_Purpose}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      Loan_Purpose:
                        e.target.value as LoanApplicationPayload["Loan_Purpose"],
                    }))
                  }
                  className={INPUT_CLS}
                >
                  {LOAN_PURPOSE_OPTIONS.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Property Area">
                <select
                  value={form.Property_Area}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      Property_Area:
                        e.target.value as LoanApplicationPayload["Property_Area"],
                    }))
                  }
                  className={INPUT_CLS}
                >
                  {PROPERTY_AREA_OPTIONS.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Education">
                <select
                  value={form.Education_Level}
                  onChange={(e) =>
                    setForm((p) => ({
                      ...p,
                      Education_Level:
                        e.target.value as LoanApplicationPayload["Education_Level"],
                    }))
                  }
                  className={INPUT_CLS}
                >
                  {EDUCATION_LEVEL_OPTIONS.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-60"
          >
            <Sparkles className="h-4 w-4 text-emerald-400" />
            {submitting
              ? "Scoring Application..."
              : "Run Real-Time Underwriting"}
          </button>
        </form>

        <div className="space-y-5 lg:col-span-5">
          {!result ? (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center">
              <TrendingUp className="mb-3 h-10 w-10 text-slate-300" />
              <h3 className="text-base font-semibold text-slate-800">
                Awaiting Application Evaluation
              </h3>
              <p className="mt-1 max-w-xs text-xs text-slate-500">
                Adjust applicant attributes or choose a preset on the left, then
                click Run Real-Time Underwriting to inspect calibrated risk
                probabilities, SHAP drivers, and Path-to-Approval scenarios.
              </p>
            </div>
          ) : (
            <>
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <div className="mb-4 flex items-center justify-between">
                  <div>
                    <div className="text-xs font-medium text-slate-500">
                      Application {result.application_id}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      <DecisionBadge decision={result.decision} />
                      <RiskBandBadge riskBand={result.risk_band} />
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-3xl font-bold tabular-nums text-slate-900">
                      {(result.approval_probability * 100).toFixed(1)}%
                    </div>
                    <div className="text-xs text-slate-500">
                      Calibrated Approval Prob.
                    </div>
                    {probDelta !== null && Math.abs(probDelta) >= 0.001 && (
                      <div
                        className={`text-[11px] font-semibold tabular-nums ${
                          probDelta >= 0 ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        What-If {probDelta >= 0 ? "+" : ""}
                        {(probDelta * 100).toFixed(1)}% vs baseline
                      </div>
                    )}
                  </div>
                </div>

                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full transition-all ${
                      result.decision === "AUTO_APPROVE"
                        ? "bg-emerald-500"
                        : result.decision === "MANUAL_REVIEW"
                        ? "bg-amber-500"
                        : "bg-rose-500"
                    }`}
                    style={{
                      width: `${Math.min(
                        100,
                        Math.max(3, result.approval_probability * 100)
                      )}%`,
                    }}
                  />
                </div>

                <div className="mt-4 grid grid-cols-3 gap-3 border-t border-slate-100 pt-4 text-center">
                  <div>
                    <div className="text-xs text-slate-500">Est. EMI</div>
                    <div className="text-sm font-bold tabular-nums text-slate-900">
                      {formatMoney(result.estimated_monthly_emi, 2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Latency</div>
                    <div className="flex items-center justify-center gap-1 text-sm font-bold tabular-nums text-slate-900">
                      <Clock className="h-3.5 w-3.5 text-slate-400" />
                      {result.latency_ms} ms
                    </div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Model</div>
                    <div className="truncate text-xs font-semibold text-slate-700">
                      {result.model_version}
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() =>
                    downloadDecisionMemoPdf({
                      applicationId: result.application_id,
                      decision: result.decision,
                      riskBand: result.risk_band,
                      approvalProbability: result.approval_probability,
                      estimatedMonthlyEmi: result.estimated_monthly_emi,
                      modelVersion: result.model_version,
                      policyFlags: result.policy_flags,
                      topReasons: result.top_reasons,
                      payload: form,
                      formatMoney,
                    })
                  }
                  className="mt-4 flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  <FileDown className="h-3.5 w-3.5" />
                  Download Decision Memo (PDF)
                </button>
              </div>

              {counterfactual &&
                !counterfactual.already_approved &&
                counterfactual.changes.length > 0 && (
                  <div
                    className={`rounded-2xl border p-5 shadow-sm ${
                      counterfactual.projected_decision === "AUTO_APPROVE"
                        ? "border-indigo-200 bg-indigo-50/70"
                        : counterfactual.projected_decision === "MANUAL_REVIEW"
                        ? "border-amber-200 bg-amber-50/70"
                        : "border-rose-200 bg-rose-50/70"
                    }`}
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`text-xs font-bold uppercase tracking-wider ${
                          counterfactual.projected_decision === "AUTO_APPROVE"
                            ? "text-indigo-900"
                            : counterfactual.projected_decision === "MANUAL_REVIEW"
                            ? "text-amber-900"
                            : "text-rose-900"
                        }`}
                      >
                        {counterfactual.projected_decision === "AUTO_APPROVE"
                          ? "Path to Approval (Counterfactual)"
                          : counterfactual.projected_decision === "MANUAL_REVIEW"
                          ? "Path to Manual Review"
                          : "Best Feasible Improvement"}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                          counterfactual.projected_decision === "AUTO_APPROVE"
                            ? "bg-indigo-100 text-indigo-800"
                            : counterfactual.projected_decision === "MANUAL_REVIEW"
                            ? "bg-amber-100 text-amber-900"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        Target:{" "}
                        {counterfactual.projected_decision.replaceAll("_", " ")}{" "}
                        ({(counterfactual.projected_probability * 100).toFixed(1)}%)
                      </span>
                    </div>
                    <ul className="space-y-2 text-xs text-slate-800">
                      {counterfactual.changes.map((ch) => (
                        <li
                          key={ch.feature}
                          className="rounded-xl bg-white/90 px-3 py-2 ring-1 ring-slate-200/70"
                        >
                          <div className="flex items-center justify-between font-semibold">
                            <span>{ch.label}</span>
                            <span className="inline-flex items-center gap-1 font-mono text-indigo-700">
                              {formatChangeValue(ch.feature, ch.current_value)}
                              <ArrowRight className="h-3 w-3" />
                              {formatChangeValue(
                                ch.feature,
                                ch.suggested_value
                              )}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[11px] text-slate-500">
                            {ch.rationale}
                          </div>
                        </li>
                      ))}
                    </ul>
                    <button
                      type="button"
                      onClick={applyCounterfactualPath}
                      className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      <Sliders className="h-3.5 w-3.5" />
                      Apply to Live What-If Simulator
                    </button>
                  </div>
                )}

              {result.policy_flags.length > 0 ? (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
                  <div className="mb-1.5 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-900">
                    <AlertTriangle className="h-4 w-4 text-amber-600" />
                    Policy Guardrail Alerts
                  </div>
                  <ul className="space-y-1 text-xs text-amber-900">
                    {result.policy_flags.map((flag, i) => (
                      <li key={i}>• {flag}</li>
                    ))}
                  </ul>
                </div>
              ) : (
                <div className="flex items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  Passed all deterministic SecureTrust Bank policy guardrails.
                </div>
              )}

              {result.ratios && (
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
                    Engineered Underwriting Ratios
                  </h3>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <RatioTile
                      label="Total Income"
                      value={`${formatMoney(result.ratios.total_income)}/mo`}
                    />
                    <RatioTile
                      label="Loan / Annual Inc."
                      value={`${result.ratios.loan_to_income.toFixed(2)}x`}
                    />
                    <RatioTile
                      label="Loan / Collateral"
                      value={`${(result.ratios.loan_to_collateral * 100).toFixed(0)}%`}
                    />
                    <RatioTile
                      label="EMI / Income"
                      value={`${(result.ratios.emi_to_income * 100).toFixed(1)}%`}
                    />
                    <RatioTile
                      label="Savings / Loan"
                      value={`${(result.ratios.savings_to_loan * 100).toFixed(0)}%`}
                    />
                    <RatioTile
                      label="Inc. / Dependent"
                      value={formatMoney(result.ratios.income_per_dependent)}
                    />
                  </div>
                </div>
              )}

              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
                  SHAP / Model Reason Attribution
                </h3>
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={shapChartData}
                      layout="vertical"
                      margin={{ left: 12, right: 20 }}
                    >
                      <XAxis
                        type="number"
                        domain={shapDomain}
                        tick={{ fontSize: 11 }}
                      />
                      <YAxis
                        type="category"
                        dataKey="name"
                        width={110}
                        tick={{ fontSize: 11 }}
                      />
                      <ReferenceLine
                        x={0}
                        stroke="#94a3b8"
                        strokeDasharray="3 3"
                      />
                      <Tooltip />
                      <Bar dataKey="impact" radius={[4, 4, 4, 4]}>
                        {shapChartData.map((entry, idx) => (
                          <Cell
                            key={idx}
                            fill={entry.positive ? "#10b981" : "#f43f5e"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <ul className="mt-3 space-y-1.5 border-t border-slate-100 pt-3 text-xs">
                  {result.top_reasons.map((r) => (
                    <li
                      key={r.feature}
                      className="flex items-center justify-between text-slate-700"
                    >
                      <span>{r.reason}</span>
                      <span
                        className={`font-mono font-semibold ${
                          r.direction === "positive"
                            ? "text-emerald-600"
                            : "text-rose-600"
                        }`}
                      >
                        {r.impact >= 0 ? "+" : ""}
                        {r.impact.toFixed(3)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </AppShell>
  );
}

const INPUT_CLS =
  "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-900 focus:outline-none";

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">
        {label}
      </span>
      {children}
    </label>
  );
}

function RatioTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-slate-50 px-3 py-2.5">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className="text-sm font-semibold tabular-nums text-slate-900">
        {value}
      </div>
    </div>
  );
}
