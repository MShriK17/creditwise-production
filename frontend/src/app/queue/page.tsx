"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  FileDown,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DecisionBadge, RiskBandBadge } from "@/components/DecisionBadge";
import {
  fetchAuditRecords,
  getStoredUser,
  submitManualOverride,
} from "@/lib/api";
import { useCurrency } from "@/lib/currency";
import { downloadDecisionMemoPdf } from "@/lib/pdfMemo";
import type { AuditRecord } from "@/lib/types";

export default function ReviewQueuePage() {
  const router = useRouter();
  const { formatMoney } = useCurrency();
  const [items, setItems] = useState<AuditRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [totalPages, setTotalPages] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [decisionFilter, setDecisionFilter] = useState<string>("MANUAL_REVIEW");
  const [pendingOnly, setPendingOnly] = useState(false);
  const [selected, setSelected] = useState<AuditRecord | null>(null);
  const [rationale, setRationale] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const user = getStoredUser();
  const canOverride =
    user?.role === "senior_officer" || user?.role === "admin";

  const loadRecords = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAuditRecords({
        decision: decisionFilter === "ALL" ? undefined : decisionFilter,
        pendingOverrideOnly: pendingOnly,
        search: searchQuery || undefined,
        page,
        pageSize,
      });
      setItems(data.items);
      setTotal(data.total);
      setTotalPages(data.total_pages);
    } catch (err) {
      if (err instanceof Error && err.message === "SESSION_EXPIRED") {
        router.replace("/login");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load queue");
    } finally {
      setLoading(false);
    }
  }, [decisionFilter, page, pageSize, pendingOnly, router, searchQuery]);

  useEffect(() => {
    loadRecords();
  }, [loadRecords]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setSearchQuery(searchInput.trim());
  };

  const handleOverride = async (decision: "APPROVE" | "REJECT") => {
    if (!selected) return;
    setError(null);
    setStatusMsg(null);
    try {
      await submitManualOverride(selected.application_id, decision, rationale);
      setStatusMsg(
        `Recorded ${decision} override for ${selected.application_id}.`
      );
      setRationale("");
      setSelected(null);
      await loadRecords();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Override failed");
    }
  };

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Underwriting Audit & Manual Review Queue
          </h1>
          <p className="text-sm text-slate-500">
            PostgreSQL-backed audit trail with search, pagination, and senior
            officer override governance.
          </p>
        </div>

        <button
          type="button"
          onClick={loadRecords}
          className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
          />
          Refresh ({total})
        </button>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {["ALL", "MANUAL_REVIEW", "AUTO_APPROVE", "AUTO_REJECT"].map(
            (tier) => (
              <button
                key={tier}
                type="button"
                onClick={() => {
                  setPage(1);
                  setDecisionFilter(tier);
                }}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  decisionFilter === tier
                    ? "bg-slate-900 text-white"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {tier.replaceAll("_", " ")}
              </button>
            )
          )}
        </div>

        <form
          onSubmit={handleSearchSubmit}
          className="flex items-center gap-1.5 sm:ml-auto"
        >
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search Application ID (CW-...)"
              className="w-56 rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-slate-900 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            Search
          </button>
          {searchQuery && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                setSearchQuery("");
                setPage(1);
              }}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Clear
            </button>
          )}
        </form>

        <label className="flex items-center gap-2 whitespace-nowrap text-xs font-medium text-slate-600">
          <input
            type="checkbox"
            checked={pendingOnly}
            onChange={(e) => {
              setPage(1);
              setPendingOnly(e.target.checked);
            }}
            className="rounded border-slate-300"
          />
          Pending officer review only
        </label>
      </div>

      {statusMsg && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          {statusMsg}
        </div>
      )}
      {error && (
        <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm lg:col-span-7">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3">Application</th>
                  <th className="px-4 py-3">Decision</th>
                  <th className="px-4 py-3">Prob.</th>
                  <th className="px-4 py-3">Loan</th>
                  <th className="px-4 py-3">Override</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.length === 0 ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-10 text-center text-slate-400"
                    >
                      No applications match the current filter.
                    </td>
                  </tr>
                ) : (
                  items.map((row) => (
                    <tr
                      key={row.application_id}
                      onClick={() => setSelected(row)}
                      className={`cursor-pointer transition hover:bg-slate-50 ${
                        selected?.application_id === row.application_id
                          ? "bg-slate-100/80"
                          : ""
                      }`}
                    >
                      <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                        <div>{row.application_id}</div>
                        <div className="text-[11px] font-normal text-slate-400">
                          {new Date(row.created_at).toLocaleString()}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <DecisionBadge decision={row.decision} />
                      </td>
                      <td className="px-4 py-3 font-semibold tabular-nums text-slate-800">
                        {(row.approval_probability * 100).toFixed(1)}%
                      </td>
                      <td className="px-4 py-3 tabular-nums text-slate-700">
                        {formatMoney(row.payload.Loan_Amount)}
                      </td>
                      <td className="px-4 py-3">
                        {row.override ? (
                          <span
                            className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                              row.override.override_decision === "APPROVE"
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-rose-50 text-rose-700"
                            }`}
                          >
                            {row.override.override_decision}
                          </span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
            <div className="flex items-center gap-2">
              <span>Rows per page:</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPage(1);
                  setPageSize(Number(e.target.value));
                }}
                className="rounded border border-slate-200 bg-white px-2 py-1 text-xs"
              >
                {[10, 25, 50].map((sz) => (
                  <option key={sz} value={sz}>
                    {sz}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-2">
              <span className="tabular-nums">
                Page {page} of {totalPages} ({total} total)
              </span>
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center rounded border border-slate-200 bg-white p-1 hover:bg-slate-100 disabled:opacity-40"
                aria-label="Previous page"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center rounded border border-slate-200 bg-white p-1 hover:bg-slate-100 disabled:opacity-40"
                aria-label="Next page"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-5">
          {!selected ? (
            <div className="py-16 text-center text-xs text-slate-400">
              Select an application row to inspect full attributes, export a
              PDF Decision Memo, and record a senior officer override.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start justify-between">
                <div>
                  <div className="font-mono text-sm font-bold text-slate-900">
                    {selected.application_id}
                  </div>
                  <div className="mt-1 flex items-center gap-2">
                    <DecisionBadge decision={selected.decision} />
                    <RiskBandBadge riskBand={selected.risk_band} />
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-xl font-bold tabular-nums text-slate-900">
                    {(selected.approval_probability * 100).toFixed(1)}%
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Submitted by {selected.actor_email}
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={() =>
                  downloadDecisionMemoPdf({
                    applicationId: selected.application_id,
                    createdAt: selected.created_at,
                    decision: selected.decision,
                    riskBand: selected.risk_band,
                    approvalProbability: selected.approval_probability,
                    estimatedMonthlyEmi: selected.estimated_monthly_emi,
                    modelVersion: selected.model_version,
                    policyFlags: selected.policy_flags,
                    topReasons: selected.top_reasons,
                    payload: selected.payload,
                    override: selected.override,
                    formatMoney,
                  })
                }
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
              >
                <FileDown className="h-3.5 w-3.5" />
                Download Decision Memo (PDF)
              </button>

              <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-3 text-xs">
                <div>
                  <span className="text-slate-500">Credit Score:</span>{" "}
                  <strong>{selected.payload.Credit_Score}</strong>
                </div>
                <div>
                  <span className="text-slate-500">DTI:</span>{" "}
                  <strong>{(selected.payload.DTI_Ratio * 100).toFixed(0)}%</strong>
                </div>
                <div>
                  <span className="text-slate-500">Income:</span>{" "}
                  <strong>
                    {formatMoney(selected.payload.Applicant_Income)}
                  </strong>
                </div>
                <div>
                  <span className="text-slate-500">Collateral:</span>{" "}
                  <strong>
                    {formatMoney(selected.payload.Collateral_Value)}
                  </strong>
                </div>
              </div>

              {selected.top_reasons.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs font-semibold text-slate-700">
                    Top Attribution Factors
                  </div>
                  <ul className="space-y-1 text-xs text-slate-600">
                    {selected.top_reasons.map((r) => (
                      <li key={r.feature} className="flex justify-between">
                        <span>{r.reason}</span>
                        <span className="font-mono">
                          {r.impact >= 0 ? "+" : ""}
                          {r.impact.toFixed(3)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {selected.override && (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <div className="font-semibold text-slate-800">
                    Existing Override: {selected.override.override_decision}
                  </div>
                  <p className="mt-1 text-slate-600">
                    {selected.override.rationale}
                  </p>
                  <div className="mt-1 text-[11px] text-slate-400">
                    By {selected.override.reviewer_email}
                  </div>
                </div>
              )}

              <div className="border-t border-slate-100 pt-4">
                <label className="mb-1.5 block text-xs font-semibold text-slate-700">
                  Officer Review Rationale
                </label>
                <textarea
                  rows={3}
                  disabled={!canOverride}
                  value={rationale}
                  onChange={(e) => setRationale(e.target.value)}
                  placeholder={
                    canOverride
                      ? "Document collateral verification, income proofs, or exception rationale (min 5 chars)..."
                      : "Sign in as senior_officer or admin to record overrides."
                  }
                  className="w-full rounded-lg border border-slate-200 p-2.5 text-xs focus:border-slate-900 focus:outline-none disabled:bg-slate-50"
                />
                <div className="mt-3 grid grid-cols-2 gap-3">
                  <button
                    type="button"
                    disabled={!canOverride || rationale.trim().length < 5}
                    onClick={() => handleOverride("APPROVE")}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-40"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve Override
                  </button>
                  <button
                    type="button"
                    disabled={!canOverride || rationale.trim().length < 5}
                    onClick={() => handleOverride("REJECT")}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-40"
                  >
                    <X className="h-3.5 w-3.5" />
                    Reject Override
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
