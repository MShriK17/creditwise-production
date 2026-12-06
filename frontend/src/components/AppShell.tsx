"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Calculator,
  ClipboardCheck,
  FileSpreadsheet,
  LogOut,
  ShieldCheck,
} from "lucide-react";
import {
  clearSession,
  fetchCurrentUser,
  fetchHealth,
  getStoredToken,
  getStoredUser,
} from "@/lib/api";
import { useCurrency } from "@/lib/currency";
import type { HealthResponse, UserProfile } from "@/lib/types";

const NAV_ITEMS = [
  { href: "/", label: "Underwrite", icon: Calculator },
  { href: "/queue", label: "Review Queue", icon: ClipboardCheck },
  { href: "/batch", label: "Batch Scoring", icon: FileSpreadsheet },
  { href: "/monitoring", label: "Fairness & Drift", icon: Activity },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { currency, setCurrency } = useCurrency();
  const [user, setUser] = useState<UserProfile | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    const token = getStoredToken();
    const stored = getStoredUser();
    if (!token || !stored) {
      clearSession();
      router.replace("/login");
      return;
    }
    setUser(stored);

    let active = true;
    fetchCurrentUser()
      .then((verifiedUser) => {
        if (active) setUser(verifiedUser);
      })
      .catch((err) => {
        if (active && err instanceof Error && err.message === "SESSION_EXPIRED") {
          router.replace("/login");
        }
      });

    fetchHealth()
      .then((h) => {
        if (active) setHealth(h);
      })
      .catch(() => {
        if (active) setHealth(null);
      });

    return () => {
      active = false;
    };
  }, [router]);

  const handleLogout = () => {
    clearSession();
    router.replace("/login");
  };

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Verifying SecureTrust session...
      </div>
    );
  }

  const compactModelVersion = health
    ? health.model_version.length > 6
      ? health.model_version.slice(-6)
      : health.model_version
    : null;

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-4 lg:gap-5">
            <Link
              href="/"
              className="flex shrink-0 items-center gap-2.5 whitespace-nowrap"
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-white shadow-sm">
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
              </div>
              <div className="whitespace-nowrap">
                <div className="text-sm font-bold tracking-tight text-slate-900">
                  CreditWise
                </div>
                <div className="text-[11px] font-medium text-slate-500">
                  SecureTrust Underwriting
                </div>
              </div>
            </Link>

            <nav className="hidden items-center gap-1 md:flex">
              {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
                const active = pathname === href;
                return (
                  <Link
                    key={href}
                    href={href}
                    className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-medium transition ${
                      active
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{label}</span>
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <div
              role="group"
              aria-label="Currency toggle"
              className="inline-flex shrink-0 whitespace-nowrap rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs font-semibold"
            >
              <button
                type="button"
                onClick={() => setCurrency("INR")}
                className={`whitespace-nowrap rounded-md px-2 py-1 transition ${
                  currency === "INR"
                    ? "bg-slate-900 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                ₹ INR
              </button>
              <button
                type="button"
                onClick={() => setCurrency("USD")}
                className={`whitespace-nowrap rounded-md px-2 py-1 transition ${
                  currency === "USD"
                    ? "bg-slate-900 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                $ USD
              </button>
            </div>

            <div
              title={health ? `Active Model Version: ${health.model_version}` : "Connecting to FastAPI"}
              className="hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs xl:flex"
            >
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  health?.status === "ok" ? "bg-emerald-500" : "bg-amber-500"
                }`}
              />
              <span className="font-medium text-slate-700">
                {compactModelVersion ? `Model • ${compactModelVersion}` : "API Offline"}
              </span>
            </div>

            <div className="hidden shrink-0 whitespace-nowrap text-right sm:block">
              <div className="text-xs font-semibold text-slate-800">
                {user.full_name}
              </div>
              <div className="text-[11px] uppercase tracking-wider text-slate-500">
                {user.role.replace("_", " ")}
              </div>
            </div>

            <button
              onClick={handleLogout}
              type="button"
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            >
              <LogOut className="h-3.5 w-3.5 shrink-0" />
              <span>Sign out</span>
            </button>
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto border-t border-slate-100 px-4 py-2 md:hidden">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const active = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium ${
                  active
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span>{label}</span>
              </Link>
            );
          })}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl scroll-mt-20 px-4 pb-10 pt-8 sm:px-6">
        {children}
      </main>
    </div>
  );
}
