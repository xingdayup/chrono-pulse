import { getAdminToken } from "@/lib/session";
import type {
  AdminConflict,
  AdminSettingsResponse,
  PublicReportDetail,
  PublicReportSummary,
  ReportAdminDetail,
  RunSummary,
  TimelineEntity,
} from "@/lib/types";

export const API_BASE_URL = (process.env.API_BASE_URL || "http://127.0.0.1:8000").replace(
  /\/+$/,
  ""
);

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function parseErrorDetail(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail
        .map((d: { loc?: unknown[]; msg?: string }) =>
          d?.loc ? `${d.loc.join(".")}: ${d.msg}` : d?.msg || JSON.stringify(d)
        )
        .join("; ");
    }
    return JSON.stringify(data);
  } catch {
    return resp.statusText || `HTTP ${resp.status}`;
  }
}

export async function apiFetchPublic<T>(path: string): Promise<T> {
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    cache: "no-store",
    headers: { Accept: "application/json" },
  });
  if (!resp.ok) {
    throw new ApiError(resp.status, await parseErrorDetail(resp));
  }
  return (await resp.json()) as T;
}

export async function apiFetchAdmin<T>(path: string, init?: RequestInit): Promise<T> {
  const token = await getAdminToken();
  if (!token) {
    throw new ApiError(401, "Missing admin session.");
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(init?.headers || {}),
      Authorization: `Bearer ${token}`,
    },
  });
  if (!resp.ok) {
    throw new ApiError(resp.status, await parseErrorDetail(resp));
  }
  return (await resp.json()) as T;
}

export async function fetchPublicReports(runType?: string): Promise<PublicReportSummary[]> {
  const qs = runType ? `?type=${encodeURIComponent(runType)}` : "";
  return apiFetchPublic<PublicReportSummary[]>(`/api/public/reports${qs}`);
}

export async function fetchPublicReport(slug: string): Promise<PublicReportDetail | null> {
  try {
    return await apiFetchPublic<PublicReportDetail>(
      `/api/public/reports/${encodeURIComponent(slug)}`
    );
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

export async function fetchPublicTimeline(kind?: string): Promise<TimelineEntity[]> {
  const qs = kind ? `?kind=${encodeURIComponent(kind)}` : "";
  return apiFetchPublic<TimelineEntity[]>(`/api/public/timeline${qs}`);
}

export async function fetchAdminRuns(status?: string): Promise<RunSummary[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetchAdmin<RunSummary[]>(`/api/admin/runs${qs}`);
}

export async function fetchAdminReport(reportId: number): Promise<ReportAdminDetail> {
  return apiFetchAdmin<ReportAdminDetail>(`/api/admin/reports/${reportId}`);
}

export async function fetchAdminSettings(): Promise<AdminSettingsResponse> {
  return apiFetchAdmin<AdminSettingsResponse>("/api/admin/settings");
}

export async function fetchAdminConflicts(): Promise<AdminConflict[]> {
  return apiFetchAdmin<AdminConflict[]>("/api/admin/conflicts");
}
