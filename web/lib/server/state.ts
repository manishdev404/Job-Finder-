// /api/state from Supabase: the same answer jobradar/web/server.py gives.
import { count, meta, selectAll } from "./cloud";
import { pendingChanges } from "./online";
import { statusNow } from "./pending";
import type { Crawl, Job } from "../types";

type StateMeta = {
  companies?: string[]; crawls?: Crawl[]; crawled?: number; listed?: number;
  threshold?: number; scoring?: boolean; synced_at?: number;
};

// No description: it is searched in Supabase (/api/search), never shipped.
const JOB_COLS = "id,company,title,url,location,score,reason,domain,source,breakdown," +
  "posted_at,first_seen,closed_at,experience,role,role_rank,role_bonus,work_mode," +
  "employment_type,salary,closes_at,first_posted,skills,skills_nice";

// Round-robin across companies, scored jobs first (server.py _mosaic): the
// grid shows every company early instead of a block of one company's roles.
function mosaic(jobs: Job[], limit: number): Job[] {
  const buckets = new Map<string, Job[]>();
  const sorted = [...jobs].sort((a, b) =>
    Number(a.score === null) - Number(b.score === null) || (b.score ?? 0) - (a.score ?? 0));
  for (const j of sorted) {
    const list = buckets.get(j.company);
    if (list) list.push(j); else buckets.set(j.company, [j]);
  }
  const out: Job[] = [];
  while (buckets.size && out.length < limit) {
    for (const [company, list] of buckets) {
      const next = list.shift();
      if (!next) { buckets.delete(company); continue; }
      out.push(next);
      if (out.length >= limit) break;
    }
  }
  return out;
}

export async function cloudState() {
  const [rows, apps, m, inDb, closed, changes] = await Promise.all([
    selectAll<Job>("jobs", `select=${JOB_COLS}&closed_at=is.null`),
    selectAll<{ id: number; job_id: string | null; status: string; updated_at: number }>(
      "applications", "select=id,job_id,status,updated_at&job_id=not.is.null"),
    meta<StateMeta>("state"),
    count("companies"),
    count("jobs", "closed_at=not.is.null"),
    pendingChanges(),
  ]);

  // Each job's latest application, as the SQL subquery does locally.
  const latest = new Map<string, (typeof apps)[number]>();
  for (const a of apps) {
    const had = latest.get(a.job_id!);
    if (!had || a.updated_at > had.updated_at) latest.set(a.job_id!, a);
  }
  // ORDER BY score + role_bonus DESC NULLS LAST, role_rank, company, title
  const rank = (j: Job) => (j.score === null ? null : j.score + (j.role_bonus ?? 0));
  rows.sort((a, b) => {
    const ra = rank(a), rb = rank(b);
    if (ra !== rb) return ra === null ? 1 : rb === null ? -1 : rb - ra;
    return (a.role_rank ?? 0) - (b.role_rank ?? 0) || a.company.localeCompare(b.company) ||
      a.title.localeCompare(b.title);
  });
  // its status: a newer one set online (not taken by the laptop yet), else the synced one
  for (const j of rows) j.app_status = statusNow(changes, latest.get(j.id) ?? null, j.id);

  const jobs = mosaic(rows, 4000);
  const scored = jobs.filter((j) => j.score !== null);
  const threshold = m?.threshold ?? 6;
  return {
    jobs,
    companies: m?.companies ?? [],
    crawls: m?.crawls ?? [],
    stats: {
      crawled: m?.crawled ?? 0,
      listed: m?.listed ?? 0,
      in_db: inDb,
      checked: scored.length,
      total: jobs.length,
      closed,
      would_hire: scored.filter((j) => (j.score ?? 0) >= threshold).length,
      avg: scored.length
        ? Math.round((scored.reduce((a, j) => a + (j.score ?? 0), 0) / scored.length / 10) * 100) / 100
        : 0,
      threshold,
    },
    scanning: false,
    scan_days: 0,
    scan_by: "posted",
    scan_started: 0,
    scoring: m?.scoring ?? false,
    cloud: true,                     // the page hides Scan and editing
    synced_at: m?.synced_at ?? null, // when the laptop last pushed
  };
}
