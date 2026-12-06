"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Play,
  ShieldAlert,
  UserPlus,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import {
  createAdminUser,
  fetchAdminUsers,
  fetchLatestDrift,
  fetchMetricsOverview,
  getStoredUser,
  triggerDriftEvaluation,
  updateAdminUser,
} from "@/lib/api";
import type {
  AdminUserOut,
  DriftReportResponse,
  MetricsOverviewResponse,
} from "@/lib/types";

export default function MonitoringPage() {
  const router = useRouter();
  const [overview, setOverview] = useState<MetricsOverviewResponse | null>(
    null
  );
  const [drift, setDrift] = useState<DriftReportResponse | null>(null);
  const [adminUsers, setAdminUsers] = useState<AdminUserOut[]>([]);
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState("underwriter");
  const [runningDrift, setRunningDrift] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const user = getStoredUser();
  const canRunDrift =
    user?.role === "senior_officer" || user?.role === "admin";
  const isAdmin = user?.role === "admin";

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [ov, dr] = await Promise.all([
        fetchMetricsOverview(),
        fetchLatestDrift(),
      ]);
      setOverview(ov);
      setDrift(dr);
      if (isAdmin) {
        const users = await fetchAdminUsers();
        setAdminUsers(users);
      }
    } catch (err) {
      if (err instanceof Error && err.message === "SESSION_EXPIRED") {
        router.replace("/login");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load metrics");
    }
  }, [isAdmin, router]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleEvaluateDrift = async () => {
    setRunningDrift(true);
    setError(null);
    try {
      const res = await triggerDriftEvaluation(200);
      setDrift(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Drift evaluation failed");
    } finally {
      setRunningDrift(false);
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await createAdminUser({
        email: newEmail,
        full_name: newName,
        password: newPassword,
        role: newRole,
      });
      setNewEmail("");
      setNewName("");
      setNewPassword("");
      const users = await fetchAdminUsers();
      setAdminUsers(users);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    }
  };

  const toggleUserActive = async (target: AdminUserOut) => {
    setError(null);
    try {
      await updateAdminUser(target.id, { is_active: !target.is_active });
      const users = await fetchAdminUsers();
      setAdminUsers(users);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    }
  };

  const cvChartData = overview?.training_metrics?.cv_summary
    ? Object.entries(overview.training_metrics.cv_summary).map(([name, m]) => ({
        model: name.replaceAll("_", " "),
        ROC_AUC: Number(m.cv_roc_auc.toFixed(4)),
        PR_AUC: Number(m.cv_pr_auc.toFixed(4)),
        F1: Number(m.cv_f1.toFixed(4)),
      }))
    : [];

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Model Governance, Fairness & Drift Monitoring
          </h1>
          <p className="text-sm text-slate-500">
            Cross-validation benchmarks, 80%-rule disparate impact compliance,
            and live PSI/KS feature drift telemetry.
          </p>
        </div>

        <button
          type="button"
          disabled={!canRunDrift || runningDrift}
          onClick={handleEvaluateDrift}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
        >
          <Play className="h-3.5 w-3.5 text-emerald-400" />
          {runningDrift ? "Evaluating Drift..." : "Run Drift Check"}
        </button>
      </div>

      {error && (
        <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {overview && (
        <div className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <KpiCard
            label="Total Scored Applications"
            value={String(overview.total_predictions)}
          />
          <KpiCard
            label="Officer Overrides"
            value={String(overview.override_count)}
          />
          <KpiCard
            label="Avg Inference Latency"
            value={`${overview.avg_latency_ms} ms`}
          />
          <KpiCard
            label="Avg Approval Prob."
            value={`${(overview.avg_approval_probability * 100).toFixed(1)}%`}
          />
        </div>
      )}

      <div className="mb-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-7">
          <h2 className="mb-4 text-sm font-bold text-slate-900">
            5-Fold Stratified CV Model Benchmark
          </h2>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={cvChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="model" tick={{ fontSize: 11 }} />
                <YAxis domain={[0.6, 1.0]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="ROC_AUC" fill="#0f172a" radius={[4, 4, 0, 0]} />
                <Bar dataKey="PR_AUC" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="F1" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          {overview?.training_metrics?.test_metrics && (
            <div className="mt-4 flex flex-wrap gap-3 border-t border-slate-100 pt-3 text-xs text-slate-600">
              <span>
                Winner:{" "}
                <strong className="text-slate-900">
                  {overview.training_metrics.test_metrics.winning_model}
                </strong>
              </span>
              <span>
                Test ROC-AUC:{" "}
                <strong>{overview.training_metrics.test_metrics.roc_auc}</strong>
              </span>
              <span>
                Test PR-AUC:{" "}
                <strong>{overview.training_metrics.test_metrics.pr_auc}</strong>
              </span>
              {overview.training_metrics.test_metrics.brier_score !==
                undefined && (
                <span>
                  Brier:{" "}
                  <strong>
                    {overview.training_metrics.test_metrics.brier_score}
                  </strong>
                </span>
              )}
              {overview.training_metrics.test_metrics.ece !== undefined && (
                <span>
                  ECE:{" "}
                  <strong>{overview.training_metrics.test_metrics.ece}</strong>
                </span>
              )}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-5">
          <h2 className="mb-4 text-sm font-bold text-slate-900">
            Post-Hoc Fairness Parity Audit
          </h2>
          <div className="space-y-4">
            {overview?.training_metrics?.fairness_audit ? (
              Object.entries(overview.training_metrics.fairness_audit).map(
                ([groupName, metrics]) => {
                  const disparity = metrics._max_disparity ?? 0;
                  const diRatio = metrics._disparate_impact_ratio;
                  const diViolation = diRatio !== undefined && diRatio < 0.8;
                  const entries = Object.entries(metrics).filter(
                    ([k]) => !k.startsWith("_")
                  );
                  return (
                    <div
                      key={groupName}
                      className={`rounded-xl border p-3.5 ${
                        diViolation
                          ? "border-amber-300 bg-amber-50/70"
                          : "border-slate-100 bg-slate-50"
                      }`}
                    >
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-bold text-slate-800">
                          {groupName.replaceAll("_", " ")}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                              disparity <= 0.1
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-amber-100 text-amber-800"
                            }`}
                          >
                            Disparity {(disparity * 100).toFixed(2)}%
                          </span>
                          {diRatio !== undefined && (
                            <span
                              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                                diRatio < 0.75
                                  ? "bg-rose-100 text-rose-800 ring-1 ring-rose-300"
                                  : diRatio < 0.8
                                  ? "bg-amber-100 text-amber-900 ring-1 ring-amber-300"
                                  : "bg-emerald-50 text-emerald-700"
                              }`}
                            >
                              {diViolation && (
                                <ShieldAlert className="h-3 w-3" />
                              )}
                              DI {diRatio.toFixed(2)}
                              {diViolation ? " (< 0.80 Alert)" : ""}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {entries.map(([sub, rate]) => (
                          <div
                            key={sub}
                            className="rounded-lg bg-white px-2.5 py-1 text-xs ring-1 ring-slate-200"
                          >
                            <span className="text-slate-500">{sub}: </span>
                            <strong className="tabular-nums text-slate-900">
                              {(rate * 100).toFixed(1)}%
                            </strong>
                          </div>
                        ))}
                      </div>
                      {diViolation && (
                        <div className="mt-2 flex items-center gap-1.5 text-[11px] font-medium text-amber-900">
                          <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                          80% Disparate Impact threshold breached — review
                          geographic/group calibration before production rollouts.
                        </div>
                      )}
                    </div>
                  );
                }
              )
            ) : (
              <div className="text-xs text-slate-400">
                No training metrics available.
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-slate-700" />
            <h2 className="text-sm font-bold text-slate-900">
              Production Feature & Prediction Drift (PSI / KS / Chi-Square)
            </h2>
          </div>

          {drift && (
            <div className="flex items-center gap-2 text-xs">
              {drift.overall_drift_detected ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-3 py-1 font-semibold text-rose-700">
                  <AlertCircle className="h-3.5 w-3.5" />
                  Drift Detected ({drift.drifted_features_count} features)
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-3 py-1 font-semibold text-emerald-700">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Distribution Stable
                </span>
              )}
              <span className="text-slate-500">
                Samples: {drift.sample_count} vs {drift.reference_sample_count}
              </span>
            </div>
          )}
        </div>

        {!drift || drift.features.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-400">
            Score at least 5 applications and click Run Drift Check to evaluate
            live production distributions against the training reference profile.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Feature</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">PSI</th>
                  <th className="px-4 py-2.5">p-value</th>
                  <th className="px-4 py-2.5">Ref Mean</th>
                  <th className="px-4 py-2.5">Live Mean</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {drift.features.map((f) => (
                  <tr key={f.feature}>
                    <td className="px-4 py-2.5 font-medium text-slate-900">
                      {f.feature}
                    </td>
                    <td className="px-4 py-2.5 text-slate-500">{f.kind}</td>
                    <td className="px-4 py-2.5 font-mono tabular-nums">
                      {f.psi.toFixed(4)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums">
                      {f.p_value.toFixed(4)}
                    </td>
                    <td className="px-4 py-2.5 tabular-nums text-slate-600">
                      {f.reference_mean ?? "—"}
                    </td>
                    <td className="px-4 py-2.5 tabular-nums text-slate-600">
                      {f.current_mean ?? "—"}
                    </td>
                    <td className="px-4 py-2.5">
                      {f.drifted ? (
                        <span className="rounded bg-rose-50 px-2 py-0.5 font-semibold text-rose-700">
                          DRIFT
                        </span>
                      ) : f.warning ? (
                        <span className="rounded bg-amber-50 px-2 py-0.5 font-semibold text-amber-800">
                          WARN
                        </span>
                      ) : (
                        <span className="rounded bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
                          OK
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {isAdmin && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center gap-2">
            <Users className="h-4 w-4 text-slate-700" />
            <h2 className="text-sm font-bold text-slate-900">
              Admin User & RBAC Directory (/v1/admin/users)
            </h2>
          </div>

          <form
            onSubmit={handleCreateUser}
            className="mb-5 grid grid-cols-1 gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-5"
          >
            <input
              type="email"
              required
              placeholder="Email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs"
            />
            <input
              type="text"
              required
              placeholder="Full Name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="Password (8+ chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs"
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs"
            >
              <option value="underwriter">underwriter</option>
              <option value="senior_officer">senior_officer</option>
              <option value="admin">admin</option>
              <option value="service">service</option>
            </select>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <UserPlus className="h-3.5 w-3.5" />
              Add User
            </button>
          </form>

          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2">Name</th>
                  <th className="px-4 py-2">Email</th>
                  <th className="px-4 py-2">Role</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {adminUsers.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-2 font-medium text-slate-900">
                      {u.full_name}
                    </td>
                    <td className="px-4 py-2 text-slate-600">{u.email}</td>
                    <td className="px-4 py-2 font-mono">{u.role}</td>
                    <td className="px-4 py-2">
                      <span
                        className={`rounded px-2 py-0.5 font-semibold ${
                          u.is_active
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-slate-100 text-slate-500"
                        }`}
                      >
                        {u.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                    <td className="px-4 py-2">
                      {u.id !== user?.id && (
                        <button
                          type="button"
                          onClick={() => toggleUserActive(u)}
                          className="text-xs font-semibold text-indigo-600 hover:underline"
                        >
                          {u.is_active ? "Disable" : "Activate"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </AppShell>
  );
}

function KpiCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
        {value}
      </div>
    </div>
  );
}
