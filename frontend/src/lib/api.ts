import type {
  AdminUserOut,
  BatchLoanItemPayload,
  BatchLoanResponse,
  CounterfactualResponse,
  DriftReportResponse,
  HealthResponse,
  LoanApplicationPayload,
  LoanDecisionResponse,
  MetricsOverviewResponse,
  PaginatedAuditResponse,
  TokenResponse,
  UserProfile,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

const TOKEN_KEY = "creditwise_jwt";
const USER_KEY = "creditwise_user";

export function getApiBaseUrl(): string {
  return API_BASE;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): UserProfile | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserProfile;
  } catch {
    return null;
  }
}

export function setStoredSession(token: string, user: UserProfile): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  requireAuth = true
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (requireAuth) {
    const token = getStoredToken();
    if (!token) {
      clearSession();
      throw new Error("SESSION_EXPIRED");
    }
    headers.set("Authorization", `Bearer ${token}`);
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new Error(
      `Cannot reach CreditWise API at ${API_BASE}. Make sure the FastAPI server is running.`
    );
  }

  if (resp.status === 401 && requireAuth) {
    clearSession();
    throw new Error("SESSION_EXPIRED");
  }

  if (!resp.ok) {
    let message = `API request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === "string") {
        message = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        message = errBody.detail.map((d: { msg?: string }) => d.msg).join("; ");
      }
    } catch {
      // Ignore JSON parse failure on non-JSON error bodies
    }
    throw new Error(message);
  }

  return (await resp.json()) as T;
}

export async function loginUser(
  email: string,
  password: string
): Promise<TokenResponse> {
  const res = await apiRequest<TokenResponse>(
    "/v1/auth/login",
    {
      method: "POST",
      body: JSON.stringify({ email, password }),
    },
    false
  );
  setStoredSession(res.access_token, res.user);
  return res;
}

export async function registerUser(
  email: string,
  fullName: string,
  password: string
): Promise<TokenResponse> {
  const res = await apiRequest<TokenResponse>(
    "/v1/auth/register",
    {
      method: "POST",
      body: JSON.stringify({ email, full_name: fullName, password }),
    },
    false
  );
  setStoredSession(res.access_token, res.user);
  return res;
}

export async function fetchCurrentUser(): Promise<UserProfile> {
  const profile = await apiRequest<UserProfile>("/v1/auth/me");
  const token = getStoredToken();
  if (token) {
    setStoredSession(token, profile);
  }
  return profile;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/health", { method: "GET" }, false);
}

export async function predictLoan(
  payload: LoanApplicationPayload
): Promise<LoanDecisionResponse> {
  return apiRequest<LoanDecisionResponse>("/v1/predict", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function batchPredictLoans(
  applications: Array<LoanApplicationPayload | BatchLoanItemPayload>,
  imputeMissing = true,
  signal?: AbortSignal
): Promise<BatchLoanResponse> {
  return apiRequest<BatchLoanResponse>("/v1/batch-predict", {
    method: "POST",
    body: JSON.stringify({ applications, impute_missing: imputeMissing }),
    signal,
  });
}

export async function fetchCounterfactual(
  payload: LoanApplicationPayload,
  signal?: AbortSignal
): Promise<CounterfactualResponse> {
  return apiRequest<CounterfactualResponse>("/v1/counterfactual", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function fetchAdminUsers(): Promise<AdminUserOut[]> {
  return apiRequest<AdminUserOut[]>("/v1/admin/users");
}

export async function createAdminUser(payload: {
  email: string;
  full_name: string;
  password: string;
  role: string;
}): Promise<AdminUserOut> {
  return apiRequest<AdminUserOut>("/v1/admin/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateAdminUser(
  userId: number,
  payload: { role?: string; is_active?: boolean }
): Promise<AdminUserOut> {
  return apiRequest<AdminUserOut>(`/v1/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function fetchAuditRecords(params: {
  decision?: string;
  pendingOverrideOnly?: boolean;
  search?: string;
  page?: number;
  pageSize?: number;
}): Promise<PaginatedAuditResponse> {
  const qs = new URLSearchParams();
  if (params.decision) qs.set("decision", params.decision);
  if (params.pendingOverrideOnly) qs.set("pending_override_only", "true");
  if (params.search && params.search.trim()) qs.set("search", params.search.trim());
  qs.set("page", String(params.page ?? 1));
  qs.set("page_size", String(params.pageSize ?? 25));
  return apiRequest<PaginatedAuditResponse>(`/v1/audit?${qs.toString()}`);
}

export async function submitManualOverride(
  applicationId: string,
  overrideDecision: "APPROVE" | "REJECT",
  rationale: string
) {
  return apiRequest(`/v1/applications/${applicationId}/override`, {
    method: "POST",
    body: JSON.stringify({
      override_decision: overrideDecision,
      rationale,
    }),
  });
}

export async function fetchMetricsOverview(): Promise<MetricsOverviewResponse> {
  return apiRequest<MetricsOverviewResponse>("/v1/metrics/overview");
}

export async function fetchLatestDrift(): Promise<DriftReportResponse | null> {
  return apiRequest<DriftReportResponse | null>("/v1/drift/latest");
}

export async function triggerDriftEvaluation(
  windowSize = 200
): Promise<DriftReportResponse> {
  return apiRequest<DriftReportResponse>(
    `/v1/drift/evaluate?window_size=${windowSize}`,
    { method: "POST" }
  );
}
