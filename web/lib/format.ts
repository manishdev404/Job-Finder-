import type { DateBy, Job } from "./types";

// Tile tint: score 0-10 -> s1..s5; not scored -> none.
export function bucket(score: number | null | undefined): string {
  if (score === null || score === undefined) return "";
  return "s" + Math.min(5, Math.max(1, Math.ceil(score / 2)));
}

export function logoUrl(domain?: string | null): string {
  return domain ? `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64` : "";
}

export function initials(name?: string | null): string {
  return (name || "?").slice(0, 2).toUpperCase();
}

export function safeParse(s: string): Record<string, number> {
  try { return JSON.parse(s) || {}; } catch { return {}; }
}

export function dayLabel(ts: number): string {
  return new Date(ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function fmtDate(ts?: number | null): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

// "12s", "4m", "2h" since a unix time.
export function ago(ts?: number | null): string {
  if (!ts) return "";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.round(s)}s`;
  if (s < 3600) return `${Math.round(s / 60)}m`;
  return `${Math.round(s / 3600)}h`;
}

// When the job went up, by the job site. A job the site gives no date for
// counts as posted the day Job Radar found it (store.py saves it so), and
// first_seen stands in for any row saved before that rule reached it.
export const postedAt = (job: Job): number => job.posted_at || job.first_seen || 0;
// When Job Radar found the job and saved it.
export const addedAt = (job: Job): number => job.first_seen || 0;
export const dateOf = (job: Job, by: DateBy): number => (by === "added" ? addedAt(job) : postedAt(job));

function daysAgo(t: number): string {
  const days = Math.floor((Date.now() / 1000 - t) / 86400);
  return days < 1 ? "today" : days === 1 ? "1 day ago" : `${days} days ago`;
}

export function postedLabel(job: Job): string {
  const t = postedAt(job);
  return t ? `posted ${daysAgo(t)}` : "posting date unknown";
}

export function addedLabel(job: Job): string {
  const t = addedAt(job);
  return t ? `added ${daysAgo(t)}` : "";
}

export function splitSkills(v: string | string[] | null | undefined): string[] {
  if (Array.isArray(v)) return v;
  return (v || "").split(", ").filter(Boolean);
}

export const hasScore = (j: Job) => j.score !== null && j.score !== undefined;
