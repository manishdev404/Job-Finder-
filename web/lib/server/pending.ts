// Status changes set on the online copy that the laptop has not taken yet
// (Supabase status_changes), laid over the rows it synced, so the online page
// shows them at once. A change counts when it is newer than the synced
// status; once the laptop takes it, the synced row carries it instead.
//
// No imports: tests/online_check.js compiles this file on its own.

export type Change = { id: number; job_id: string | null; app_id: number | null; status: string; at: number };
type Synced = { id: number; job_id?: string | null; status: string; updated_at: number };
type Event = { status: string; at: number };

// The changes made online since `app` was synced - by its id or its job's -
// oldest first; for a job with no application yet (app null), its job's.
export function changesFor(changes: Change[], app: Synced | null, jobId: string | null): Change[] {
  return changes
    .filter((c) => ((app && c.app_id === app.id) || (jobId && c.job_id === jobId)) &&
      (!app || c.at > app.updated_at))
    .sort((a, b) => a.at - b.at || a.id - b.id);
}

// The status a job or application shows: its newest change made online, else the synced one.
export function statusNow(changes: Change[], app: Synced | null, jobId: string | null): string | null {
  const mine = changesFor(changes, app, jobId);
  return mine.length ? mine[mine.length - 1].status : app?.status ?? null;
}

// History rows with their online changes applied: status, date, and each
// change in the row's events. Also the jobs changed online that have no
// history row yet, newest change each, for the caller to make rows of.
export function overlayApplications<A extends Synced & { applied_at?: number | null; events?: Event[] }>(
  apps: A[], changes: Change[],
): { apps: A[]; newJobs: Change[][] } {
  const out = apps.map((a) => {
    const mine = changesFor(changes, a, a.job_id ?? null);
    if (!mine.length) return a;
    const last = mine[mine.length - 1];
    const applied = mine.find((c) => c.status === "applied");
    return {
      ...a,
      status: last.status,
      updated_at: last.at,
      // the first move to applied is the application date, as on the laptop
      applied_at: a.applied_at ?? (applied ? applied.at : null),
      events: [...(a.events ?? []), ...mine.map((c) => ({ status: c.status, at: c.at }))],
    };
  });
  const known = new Set(apps.map((a) => a.job_id).filter(Boolean));
  const byJob = new Map<string, Change[]>();
  for (const c of changes) {
    if (c.app_id !== null || !c.job_id || known.has(c.job_id)) continue;
    byJob.set(c.job_id, [...(byJob.get(c.job_id) ?? []), c]);
  }
  const newJobs = [...byJob.values()].map((list) => list.sort((a, b) => a.at - b.at || a.id - b.id));
  return { apps: out, newJobs };
}
