// Every call to the backend goes through this file. Today that is the Python
// server (through the /api rewrite in next.config.ts); when the data moves to
// Firebase, these functions change and the pages do not.
import type {
  AddJobProgress, Application, DateBy, Profile, SkillsResponse, StateResponse, SyncResult, SyncStatus,
} from "./types";

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : `server error ${r.status}`);
  }
  return r.json() as Promise<T>;
}

// --- jobs page ---
export const getState = () => request<StateResponse>("/api/state");
export const getProfile = () => request<Profile>("/api/profile");
export const getSkills = () => request<SkillsResponse>("/api/skills");
// ids matching a text query (descriptions included); null = no query
export const searchJobs = (q: string) =>
  request<{ ids: string[] | null }>(`/api/search?q=${encodeURIComponent(q)}`);
export const setJobStatus = (jobId: string, status: string) =>
  request<{ id: number; status: string; sheet?: string }>(
    `/api/jobs/${encodeURIComponent(jobId)}/status`, "POST", { status });

// The live scan: a Server-Sent Events stream.
export function openScan(days: number, by: DateBy): EventSource {
  // smart: every careers page, companies with India tech jobs first;
  // days, by: only jobs posted (or added) in that range are scored
  return new EventSource(`/api/scan?limit=3000&smart=true&days=${days}&by=${by}`);
}

// A scan already running (after a reload, from another tab, the timer's scan):
// a snapshot of where it is, then the same events openScan gets.
export const followScan = () => new EventSource("/api/scan/follow");

// --- Supabase copy (laptop only): what waits, and the Sync buttons ---
export const getSyncStatus = () => request<SyncStatus>("/api/sync");
export const runSync = (what: "companies" | "jobs") =>
  request<{ synced: SyncResult }>(`/api/sync/${what}`, "POST");

// --- Add job: started here, read in the background, its progress asked for ---
export const addJob = (url: string, status: string) =>
  request<{ task: string }>("/api/jobs/add", "POST", { url, status });
export const addJobProgress = (task: string) =>
  request<AddJobProgress>(`/api/jobs/add/${encodeURIComponent(task)}`);

// --- history ---
export const getApplications = () =>
  request<{ applications: Application[]; cloud?: boolean }>("/api/applications");
export const addApplication = (a: Record<string, string>) =>
  request<{ id: number; sheet?: string }>("/api/applications", "POST", a);
export const updateApplication = (id: number, patch: { status: string; notes?: string }) =>
  request<{ id: number; sheet?: string }>(`/api/applications/${id}`, "PATCH", patch);
export const deleteApplication = (id: number) => request(`/api/applications/${id}`, "DELETE");
