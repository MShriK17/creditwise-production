import type { Metadata } from "next";
import { CurrencyProvider } from "@/lib/currency";
import "./globals.css";

export const metadata: Metadata = {
  title: "CreditWise | SecureTrust Bank Underwriting Platform",
  description:
    "Real-time calibrated ML loan underwriting, policy guardrails, SHAP explainability, and drift governance.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">
        <CurrencyProvider>{children}</CurrencyProvider>
      </body>
    </html>
  );
}
