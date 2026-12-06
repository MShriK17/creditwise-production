"use client";

import React from "react";
import type { DecisionTier, RiskBand } from "@/lib/types";

export function DecisionBadge({ decision }: { decision: DecisionTier | string }) {
  const styles: Record<string, string> = {
    AUTO_APPROVE: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20",
    MANUAL_REVIEW: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20",
    AUTO_REJECT: "bg-rose-50 text-rose-700 ring-1 ring-rose-600/20",
  };
  const labels: Record<string, string> = {
    AUTO_APPROVE: "AUTO APPROVE",
    MANUAL_REVIEW: "MANUAL REVIEW",
    AUTO_REJECT: "AUTO REJECT",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold tracking-wide ${
        styles[decision] || "bg-slate-100 text-slate-700"
      }`}
    >
      {labels[decision] || decision}
    </span>
  );
}

export function RiskBandBadge({ riskBand }: { riskBand: RiskBand | string }) {
  const styles: Record<string, string> = {
    LOW: "bg-emerald-500/10 text-emerald-700",
    MEDIUM: "bg-amber-500/10 text-amber-700",
    HIGH: "bg-rose-500/10 text-rose-700",
  };
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-semibold ${
        styles[riskBand] || "bg-slate-100 text-slate-700"
      }`}
    >
      {riskBand} RISK
    </span>
  );
}
