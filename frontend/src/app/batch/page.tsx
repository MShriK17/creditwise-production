"use client";

import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Download,
  FileDown,
  FileSpreadsheet,
  Info,
  Upload,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DecisionBadge, RiskBandBadge } from "@/components/DecisionBadge";
import { batchPredictLoans } from "@/lib/api";
import { useCurrency } from "@/lib/currency";
import {
  EDUCATION_LEVEL_OPTIONS,
  EMPLOYER_CATEGORY_OPTIONS,
  EMPLOYMENT_STATUS_OPTIONS,
  LOAN_PURPOSE_OPTIONS,
  PROPERTY_AREA_OPTIONS,
  type BatchLoanItemPayload,
  type LoanDecisionResponse,
  type RowValidationError,
} from "@/lib/types";

const SAMPLE_CSV = `Applicant_Income,Coapplicant_Income,Employment_Status,Age,Dependents,Credit_Score,Existing_Loans,DTI_Ratio,Savings,Collateral_Value,Loan_Amount,Loan_Term,Loan_Purpose,Property_Area,Education_Level,Employer_Category
14500,4500,Salaried,34,1,765,1,0.22,18500,40000,18000,48,Home,Urban,Graduate,MNC
19461,9771,Contract,37,0,743,1,0.35,3573,24795,33576,72,Car,Urban,Graduate,Private
3100,0,Contract,23,2,495,4,0.69,600,4000,26000,72,Personal,Rural,Not Graduate,Private`;

const CHUNK_SIZE = 200;
const MAX_DISPLAY_ERRORS = 5;

const STRIPPED_EXTRA_COLUMNS = new Set([
  "applicant_id",
  "gender",
  "marital_status",
  "loan_approved",
  "source_dataset",
]);

const CORE_MANDATORY_COLUMNS = new Set([
  "Applicant_Income",
  "Loan_Amount",
  "Credit_Score",
  "DTI_Ratio",
]);

const REQUIRED_HEADERS = [
  "Applicant_Income",
  "Coapplicant_Income",
  "Employment_Status",
  "Age",
  "Dependents",
  "Credit_Score",
  "Existing_Loans",
  "DTI_Ratio",
  "Savings",
  "Collateral_Value",
  "Loan_Amount",
  "Loan_Term",
  "Loan_Purpose",
  "Property_Area",
  "Education_Level",
  "Employer_Category",
];

const NUMERIC_BOUNDS: Record<string, [number, number]> = {
  Applicant_Income: [0, 1e9],
  Coapplicant_Income: [0, 1e9],
  Age: [18, 80],
  Dependents: [0, 10],
  Credit_Score: [300, 900],
  Existing_Loans: [0, 20],
  DTI_Ratio: [0, 1.5],
  Savings: [0, 1e9],
  Collateral_Value: [0, 1e9],
  Loan_Amount: [0.01, 1e9],
  Loan_Term: [6, 360],
};

const ENUM_DOMAINS: Record<string, Set<string>> = {
  Employment_Status: new Set(EMPLOYMENT_STATUS_OPTIONS),
  Loan_Purpose: new Set(LOAN_PURPOSE_OPTIONS),
  Property_Area: new Set(PROPERTY_AREA_OPTIONS),
  Education_Level: new Set(EDUCATION_LEVEL_OPTIONS),
  Employer_Category: new Set(EMPLOYER_CATEGORY_OPTIONS),
};

interface ParsedCsvResult {
  validApplications: BatchLoanItemPayload[];
  strippedColumns: string[];
  validationErrors: RowValidationError[];
  skippedCount: number;
  totalRows: number;
}

function parseAndCleanCsv(
  csvText: string,
  imputeMissing: boolean
): ParsedCsvResult {
  const lines = csvText
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

  if (lines.length < 2) {
    throw new Error("CSV must contain a header row and at least one data row.");
  }

  const rawHeaders = lines[0].split(",").map((h) => h.trim());
  const strippedColumns = rawHeaders.filter((h) =>
    STRIPPED_EXTRA_COLUMNS.has(h.toLowerCase())
  );
  const keptIndices: Array<{ idx: number; header: string }> = [];
  rawHeaders.forEach((h, idx) => {
    if (!STRIPPED_EXTRA_COLUMNS.has(h.toLowerCase())) {
      keptIndices.push({ idx, header: h });
    }
  });

  const keptSet = new Set(keptIndices.map((k) => k.header));
  const missingCols = Array.from(CORE_MANDATORY_COLUMNS).filter(
    (c) => !keptSet.has(c)
  );
  const strictMissing = imputeMissing
    ? missingCols
    : REQUIRED_HEADERS.filter((c) => !keptSet.has(c));

  if (strictMissing.length > 0) {
    throw new Error(`Missing required columns: ${strictMissing.join(", ")}`);
  }

  const validApplications: BatchLoanItemPayload[] = [];
  const validationErrors: RowValidationError[] = [];
  let skippedCount = 0;

  for (let i = 1; i < lines.length; i++) {
    const vals = lines[i].split(",").map((v) => v.trim());
    const record: Record<string, string | number | null> = {};
    for (const h of REQUIRED_HEADERS) {
      record[h] = null;
    }
    const rowIssues: string[] = [];

    for (const { idx, header } of keptIndices) {
      const rawVal = vals[idx] ?? "";
      const isMandatory = CORE_MANDATORY_COLUMNS.has(header);

      if (rawVal === "" && imputeMissing && !isMandatory) {
        record[header] = null;
        continue;
      }

      if (header in NUMERIC_BOUNDS) {
        const num = Number(rawVal);
        const [minVal, maxVal] = NUMERIC_BOUNDS[header];
        if (
          rawVal === "" ||
          !Number.isFinite(num) ||
          num < minVal ||
          num > maxVal
        ) {
          rowIssues.push(`${header} invalid ('${rawVal || "empty"}')`);
        } else {
          record[header] = num;
        }
      } else if (header in ENUM_DOMAINS) {
        if (!ENUM_DOMAINS[header].has(rawVal)) {
          rowIssues.push(`${header}='${rawVal || "empty"}' unsupported`);
        } else {
          record[header] = rawVal;
        }
      }
    }

    if (rowIssues.length > 0) {
      skippedCount += 1;
      if (validationErrors.length < MAX_DISPLAY_ERRORS) {
        validationErrors.push({
          row_number: i + 1,
          reason: rowIssues.slice(0, 2).join("; "),
        });
      }
    } else {
      validApplications.push(record as unknown as BatchLoanItemPayload);
    }
  }

  return {
    validApplications,
    strippedColumns,
    validationErrors,
    skippedCount,
    totalRows: lines.length - 1,
  };
}

export default function BatchScoringPage() {
  const router = useRouter();
  const { formatMoney } = useCurrency();
  const [imputeMissing, setImputeMissing] = useState(true);
  const [decisions, setDecisions] = useState<LoanDecisionResponse[]>([]);
  const [strippedCols, setStrippedCols] = useState<string[]>([]);
  const [validationErrors, setValidationErrors] = useState<
    RowValidationError[]
  >([]);
  const [summaryStats, setSummaryStats] = useState<{
    totalRows: number;
    skippedCount: number;
  } | null>(null);
  const [progress, setProgress] = useState<{
    processed: number;
    total: number;
    chunk: number;
    totalChunks: number;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const downloadTemplate = () => {
    const blob = new Blob([SAMPLE_CSV], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "creditwise_sample_template.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const scoreCsvText = async (text: string) => {
    setError(null);
    setDecisions([]);
    setStrippedCols([]);
    setValidationErrors([]);
    setSummaryStats(null);

    let parsed: ParsedCsvResult;
    try {
      parsed = parseAndCleanCsv(text, imputeMissing);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to parse CSV.");
      return;
    }

    setStrippedCols(parsed.strippedColumns);
    setValidationErrors(parsed.validationErrors);
    setSummaryStats({
      totalRows: parsed.totalRows,
      skippedCount: parsed.skippedCount,
    });

    if (parsed.validApplications.length === 0) {
      setError("All rows failed validation; no applications were scored.");
      return;
    }

    const chunks: BatchLoanItemPayload[][] = [];
    for (let i = 0; i < parsed.validApplications.length; i += CHUNK_SIZE) {
      chunks.push(parsed.validApplications.slice(i, i + CHUNK_SIZE));
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setProgress({
      processed: 0,
      total: parsed.validApplications.length,
      chunk: 0,
      totalChunks: chunks.length,
    });

    try {
      const accumulated: LoanDecisionResponse[] = [];
      for (let c = 0; c < chunks.length; c++) {
        if (controller.signal.aborted) break;
        const res = await batchPredictLoans(
          chunks[c],
          imputeMissing,
          controller.signal
        );
        accumulated.push(...res.decisions);
        setDecisions([...accumulated]);
        setProgress({
          processed: accumulated.length,
          total: parsed.validApplications.length,
          chunk: c + 1,
          totalChunks: chunks.length,
        });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError("Batch scoring cancelled by user.");
      } else if (err instanceof Error && err.message === "SESSION_EXPIRED") {
        router.replace("/login");
        return;
      } else {
        setError(err instanceof Error ? err.message : "Batch scoring failed");
      }
    } finally {
      setLoading(false);
      abortRef.current = null;
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    e.target.value = "";
    await scoreCsvText(text);
  };

  const exportCsv = () => {
    if (!decisions.length) return;
    const header =
      "application_id,decision,approval_probability,risk_band,estimated_monthly_emi,imputed_fields,model_version,policy_flags";
    const rows = decisions.map((d) =>
      [
        d.application_id,
        d.decision,
        d.approval_probability,
        d.risk_band,
        d.estimated_monthly_emi,
        `"${(d.imputed_fields || []).join(" | ")}"`,
        d.model_version,
        `"${d.policy_flags.join(" | ").replaceAll('"', '""')}"`,
      ].join(",")
    );
    const blob = new Blob([[header, ...rows].join("\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "creditwise_batch_decisions.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const pct =
    progress && progress.total > 0
      ? Math.round((progress.processed / progress.total) * 100)
      : 0;

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Smart Batch Underwriting Pipeline
          </h1>
          <p className="text-sm text-slate-500">
            Auto-strips protected/extra columns, imputes non-core blanks via
            trained pipeline, and chunks large CSVs (200 rows/batch).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={imputeMissing}
              onChange={(e) => setImputeMissing(e.target.checked)}
              className="rounded border-slate-300"
            />
            Impute missing non-core fields
          </label>

          <button
            type="button"
            onClick={downloadTemplate}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <FileDown className="h-4 w-4" />
            Download Sample CSV Template
          </button>

          <button
            type="button"
            onClick={() => scoreCsvText(SAMPLE_CSV)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <FileSpreadsheet className="h-4 w-4" />
            Run Sample Batch (3 Apps)
          </button>

          {decisions.length > 0 && (
            <button
              type="button"
              onClick={exportCsv}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <Download className="h-4 w-4" />
              Export Scored CSV ({decisions.length})
            </button>
          )}
        </div>
      </div>

      <label className="mb-5 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-white p-8 text-center transition hover:border-slate-500">
        <Upload className="mb-2 h-8 w-8 text-slate-400" />
        <span className="text-sm font-semibold text-slate-800">
          {loading ? "Scoring chunked CSV batches..." : "Upload Loan Applications CSV"}
        </span>
        <span className="mt-1 text-xs text-slate-500">
          Protected/extra columns (Applicant_ID, Gender, Marital_Status,
          Loan_Approved) are automatically stripped prior to scoring.
        </span>
        <input
          type="file"
          accept=".csv"
          disabled={loading}
          onChange={handleFileUpload}
          className="hidden"
        />
      </label>

      {progress && (
        <div className="mb-5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-800">
              {loading
                ? `Processing chunk ${progress.chunk} of ${progress.totalChunks}`
                : "Batch scoring complete"}{" "}
              ({progress.processed} / {progress.total} valid rows)
            </span>
            <div className="flex items-center gap-3">
              <span className="font-mono font-semibold text-slate-700">
                {pct}%
              </span>
              {loading && (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel
                </button>
              )}
            </div>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full bg-emerald-500 transition-all"
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>
      )}

      {strippedCols.length > 0 && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50 px-4 py-2.5 text-xs text-sky-900">
          <Info className="h-4 w-4 shrink-0 text-sky-600" />
          <span>
            Automatically stripped protected/extra columns:{" "}
            <strong>{strippedCols.join(", ")}</strong>
          </span>
        </div>
      )}

      {summaryStats && summaryStats.skippedCount > 0 && (
        <div className="mb-5 rounded-2xl border border-amber-200 bg-amber-50 p-4">
          <div className="mb-2 flex items-center justify-between text-xs font-semibold text-amber-900">
            <span className="inline-flex items-center gap-1.5">
              <AlertTriangle className="h-4 w-4 text-amber-600" />
              Validation Summary: {summaryStats.skippedCount} of{" "}
              {summaryStats.totalRows} rows skipped (showing up to{" "}
              {MAX_DISPLAY_ERRORS} examples)
            </span>
          </div>
          <div className="overflow-hidden rounded-xl border border-amber-200 bg-white">
            <table className="min-w-full divide-y divide-amber-100 text-left text-xs">
              <thead className="bg-amber-50/70 text-[11px] font-semibold text-amber-900">
                <tr>
                  <th className="px-3 py-2">CSV Row #</th>
                  <th className="px-3 py-2">Validation Issue</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-amber-100 text-slate-700">
                {validationErrors.map((err) => (
                  <tr key={err.row_number}>
                    <td className="px-3 py-2 font-mono font-semibold">
                      Row {err.row_number}
                    </td>
                    <td className="px-3 py-2">{err.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {error && (
        <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {decisions.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Application ID</th>
                <th className="px-4 py-3">Decision</th>
                <th className="px-4 py-3">Risk</th>
                <th className="px-4 py-3">Probability</th>
                <th className="px-4 py-3">Est. EMI</th>
                <th className="px-4 py-3">Data Quality</th>
                <th className="px-4 py-3">Top Driver</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {decisions.slice(0, 200).map((d) => {
                const imputed = d.imputed_fields || [];
                return (
                  <tr key={d.application_id}>
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                      {d.application_id}
                    </td>
                    <td className="px-4 py-3">
                      <DecisionBadge decision={d.decision} />
                    </td>
                    <td className="px-4 py-3">
                      <RiskBandBadge riskBand={d.risk_band} />
                    </td>
                    <td className="px-4 py-3 font-semibold tabular-nums">
                      {(d.approval_probability * 100).toFixed(1)}%
                    </td>
                    <td className="px-4 py-3 tabular-nums">
                      {formatMoney(d.estimated_monthly_emi, 2)}
                    </td>
                    <td className="px-4 py-3">
                      {imputed.length > 0 ? (
                        <span
                          title={`Imputed fields: ${imputed.join(", ")}`}
                          className="inline-flex items-center rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200"
                        >
                          Imputed ({imputed.length})
                        </span>
                      ) : (
                        <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                          Complete
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {d.top_reasons[0]?.reason || "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {decisions.length > 200 && (
            <div className="border-t border-slate-100 bg-slate-50 px-4 py-2 text-center text-xs text-slate-500">
              Showing first 200 of {decisions.length} scored rows in preview.
              Use Export Scored CSV for all {decisions.length} decisions.
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
