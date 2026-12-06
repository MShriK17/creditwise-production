"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  ShieldCheck,
  UserPlus,
} from "lucide-react";
import {
  fetchCurrentUser,
  fetchHealth,
  getApiBaseUrl,
  getStoredToken,
  loginUser,
  registerUser,
} from "@/lib/api";
import type { HealthResponse } from "@/lib/types";

const IS_DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

const DEV_ACCOUNTS = [
  {
    label: "Underwriter",
    email: "underwriter@securetrust.bank",
    password: "Underwriter123!",
  },
  {
    label: "Senior Officer",
    email: "officer@securetrust.bank",
    password: "Officer123!",
  },
  {
    label: "Admin",
    email: "admin@securetrust.bank",
    password: "Admin123!",
  },
];

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState(
    IS_DEMO_MODE ? "officer@securetrust.bank" : ""
  );
  const [password, setPassword] = useState(IS_DEMO_MODE ? "Officer123!" : "");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [apiHealth, setApiHealth] = useState<HealthResponse | null>(null);
  const [apiChecked, setApiChecked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    if (getStoredToken()) {
      fetchCurrentUser()
        .then(() => {
          if (active) router.replace("/");
        })
        .catch(() => {
          // Invalid/expired stored token; stay on login screen
        });
    }
    fetchHealth()
      .then((res) => {
        if (active) {
          setApiHealth(res);
          setApiChecked(true);
        }
      })
      .catch(() => {
        if (active) {
          setApiHealth(null);
          setApiChecked(true);
        }
      });
    return () => {
      active = false;
    };
  }, [router]);

  const switchMode = (nextMode: "signin" | "signup") => {
    setMode(nextMode);
    setError(null);
    if (nextMode === "signup") {
      setEmail("");
      setPassword("");
      setConfirmPassword("");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === "signup") {
      if (fullName.trim().length < 2) {
        setError("Full name must be at least 2 characters.");
        return;
      }
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
    }

    setLoading(true);
    try {
      if (mode === "signin") {
        await loginUser(email.trim(), password);
      } else {
        await registerUser(email.trim(), fullName.trim(), password);
      }
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 shadow-2xl">
        <div className="mb-5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-500/10 ring-1 ring-emerald-400/30">
              <ShieldCheck className="h-6 w-6 text-emerald-400" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">
                CreditWise Portal
              </h1>
              <p className="text-xs text-slate-400">
                SecureTrust Bank Real-Time Underwriting
              </p>
            </div>
          </div>
        </div>

        <div className="mb-5 flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-[11px]">
          {!apiChecked ? (
            <span className="text-slate-400">Checking API connection...</span>
          ) : apiHealth ? (
            <span className="inline-flex items-center gap-1.5 text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              API Online ({apiHealth.model_version})
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-amber-400">
              <AlertCircle className="h-3.5 w-3.5" />
              API Unreachable ({getApiBaseUrl()})
            </span>
          )}
          <span className="text-slate-500">JWT + RBAC</span>
        </div>

        <div className="mb-5 grid grid-cols-2 rounded-xl border border-slate-800 bg-slate-950 p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => switchMode("signin")}
            className={`rounded-lg py-2 transition ${
              mode === "signin"
                ? "bg-slate-800 text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => switchMode("signup")}
            className={`rounded-lg py-2 transition ${
              mode === "signup"
                ? "bg-slate-800 text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "signup" && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Full Name
              </label>
              <input
                type="text"
                required
                minLength={2}
                autoComplete="name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                placeholder="Jane Doe"
              />
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Work Email
            </label>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
              placeholder="you@securetrust.bank"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Password
            </label>
            <div className="relative">
              <input
                type={showPassword ? "text" : "password"}
                required
                minLength={mode === "signup" ? 8 : 1}
                autoComplete={
                  mode === "signin" ? "current-password" : "new-password"
                }
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-800 py-2.5 pl-3.5 pr-10 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                placeholder={
                  mode === "signup" ? "Minimum 8 characters" : "••••••••"
                }
              />
              <button
                type="button"
                aria-label={showPassword ? "Hide password" : "Show password"}
                onClick={() => setShowPassword((prev) => !prev)}
                className="absolute inset-y-0 right-2.5 flex items-center text-slate-400 hover:text-slate-200"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
          </div>

          {mode === "signup" && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Confirm Password
              </label>
              <input
                type={showPassword ? "text" : "password"}
                required
                minLength={8}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                placeholder="Re-enter password"
              />
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60"
          >
            {mode === "signin" ? (
              <>
                <Lock className="h-4 w-4" />
                {loading ? "Signing in..." : "Sign in to Workbench"}
              </>
            ) : (
              <>
                <UserPlus className="h-4 w-4" />
                {loading ? "Creating account..." : "Create Underwriter Account"}
              </>
            )}
          </button>
        </form>

        {IS_DEMO_MODE && mode === "signin" && (
          <div className="mt-6 border-t border-slate-800 pt-4">
            <p className="mb-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Local Dev Roles
            </p>
            <div className="grid grid-cols-3 gap-2">
              {DEV_ACCOUNTS.map((acct) => (
                <button
                  key={acct.label}
                  type="button"
                  onClick={() => {
                    setEmail(acct.email);
                    setPassword(acct.password);
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-800/70 px-2 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500/50 hover:text-white"
                >
                  {acct.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
