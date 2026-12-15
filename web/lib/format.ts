import type { Job } from "./types";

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

// When the job went up, by the job site. No date known: 0, so a time range
// never lets it in on "first seen" - a 9-month-old repost is not new.
export const postedAt = (job: Job): number => job.posted_at || 0;

export function postedLabel(job: Job): string {
  const t = postedAt(job);
  if (!t) return "posting date unknown";
  const days = Math.floor((Date.now() / 1000 - t) / 86400);
  return `posted ${days < 1 ? "today" : days === 1 ? "1 day ago" : `${days} days ago`}`;
}

export function splitSkills(v: string | string[] | null | undefined): string[] {
  if (Array.isArray(v)) return v;
  return (v || "").split(", ").filter(Boolean);
}

export const hasScore = (j: Job) => j.score !== null && j.score !== undefined;
