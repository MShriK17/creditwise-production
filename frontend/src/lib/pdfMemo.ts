import { jsPDF } from "jspdf";
import type {
  LoanApplicationPayload,
  ManualOverrideInfo,
  ReasonFactor,
} from "./types";

export interface DecisionMemoInput {
  applicationId: string;
  createdAt?: string;
  decision: string;
  riskBand: string;
  approvalProbability: number;
  estimatedMonthlyEmi: number;
  modelVersion: string;
  policyFlags: string[];
  topReasons: ReasonFactor[];
  payload?: LoanApplicationPayload;
  override?: ManualOverrideInfo | null;
  formatMoney: (amount: number, decimals?: number) => string;
}

export function downloadDecisionMemoPdf(memo: DecisionMemoInput): void {
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const margin = 44;
  let y = 48;

  const addLine = (text: string, size = 10, bold = false, color: [number, number, number] = [15, 23, 42]) => {
    doc.setFont("helvetica", bold ? "bold" : "normal");
    doc.setFontSize(size);
    doc.setTextColor(...color);
    const wrapped = doc.splitTextToSize(text, 505);
    doc.text(wrapped, margin, y);
    y += wrapped.length * (size + 4) + 2;
  };

  // Header band
  doc.setFillColor(15, 23, 42);
  doc.rect(0, 0, 595, 78, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  doc.setTextColor(255, 255, 255);
  doc.text("SecureTrust Bank — CreditWise Decision Memo", margin, 36);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(10);
  doc.setTextColor(148, 163, 184);
  doc.text(
    `Application ID: ${memo.applicationId}   |   Model: ${memo.modelVersion}   |   Generated: ${new Date().toISOString()}`,
    margin,
    56
  );

  y = 104;

  // Decision Summary
  addLine("1. UNDERWRITING DECISION SUMMARY", 11, true, [30, 58, 138]);
  y += 2;
  addLine(`Final Automated Decision: ${memo.decision}   |   Risk Band: ${memo.riskBand}`, 11, true);
  addLine(
    `Calibrated Approval Probability: ${(memo.approvalProbability * 100).toFixed(2)}%   |   Estimated Monthly EMI: ${memo.formatMoney(memo.estimatedMonthlyEmi, 2)}`,
    10
  );
  if (memo.createdAt) {
    addLine(`Scored Timestamp: ${new Date(memo.createdAt).toLocaleString()}`, 9, false, [71, 85, 105]);
  }
  y += 8;

  // Applicant Snapshot
  if (memo.payload) {
    addLine("2. APPLICANT & FACILITY PROFILE", 11, true, [30, 58, 138]);
    y += 2;
    const p = memo.payload;
    addLine(
      `Primary Income: ${memo.formatMoney(p.Applicant_Income)}/mo   |   Co-applicant Income: ${memo.formatMoney(p.Coapplicant_Income)}/mo`,
      10
    );
    addLine(
      `Requested Loan: ${memo.formatMoney(p.Loan_Amount)} (${p.Loan_Term} mo, ${p.Loan_Purpose})   |   Collateral: ${memo.formatMoney(p.Collateral_Value)}`,
      10
    );
    addLine(
      `Credit Score: ${p.Credit_Score}   |   DTI Ratio: ${(p.DTI_Ratio * 100).toFixed(1)}%   |   Savings: ${memo.formatMoney(p.Savings)}`,
      10
    );
    addLine(
      `Employment: ${p.Employment_Status} (${p.Employer_Category})   |   Property Area: ${p.Property_Area}   |   Education: ${p.Education_Level}`,
      10
    );
    y += 8;
  }

  // Policy Guardrails
  addLine("3. DETERMINISTIC POLICY CHECKS", 11, true, [30, 58, 138]);
  y += 2;
  if (memo.policyFlags.length === 0) {
    addLine("PASS — All SecureTrust Bank credit policy guardrails satisfied.", 10, false, [5, 150, 105]);
  } else {
    memo.policyFlags.forEach((flag) => addLine(`• ALERT: ${flag}`, 10, false, [180, 83, 9]));
  }
  y += 8;

  // SHAP Drivers
  addLine("4. TOP MODEL ATTRIBUTION DRIVERS (SHAP)", 11, true, [30, 58, 138]);
  y += 2;
  if (memo.topReasons.length === 0) {
    addLine("No attribution factors recorded.", 10);
  } else {
    memo.topReasons.forEach((r, idx) => {
      const sign = r.impact >= 0 ? "+" : "";
      const color: [number, number, number] = r.direction === "positive" ? [5, 150, 105] : [190, 18, 60];
      addLine(
        `${idx + 1}. ${r.reason} [${r.feature}] (${sign}${r.impact.toFixed(4)})`,
        10,
        false,
        color
      );
    });
  }
  y += 8;

  // Officer Override Notes
  addLine("5. SENIOR OFFICER REVIEW & OVERRIDE", 11, true, [30, 58, 138]);
  y += 2;
  if (memo.override) {
    addLine(
      `Override Decision: ${memo.override.override_decision}   |   Reviewer: ${memo.override.reviewer_email}`,
      10,
      true
    );
    addLine(`Reviewed At: ${new Date(memo.override.reviewed_at).toLocaleString()}`, 9, false, [71, 85, 105]);
    addLine(`Rationale: ${memo.override.rationale}`, 10);
  } else {
    addLine("No manual officer override recorded for this application.", 10, false, [100, 116, 139]);
  }

  doc.save(`CreditWise_Memo_${memo.applicationId}.pdf`);
}
