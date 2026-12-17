// Application history from Supabase, shaped like server.py /api/applications,
// with the statuses set online that the laptop has not taken yet laid over it.
import { failed, json, refuse, selectAll } from "@/lib/server/cloud";
import { pendingChanges } from "@/lib/server/online";
import { overlayApplications } from "@/lib/server/pending";
import type { Application } from "@/lib/types";

export const dynamic = "force-dynamic";

type Row = Application & { updated_at: number };
type JobBits = {
  id: string; score: number | null; closed_at: number | null; company: string; title: string;
  url: string | null; location: string | null; experience: string | null; skills: string | null;
};
const JOB_BITS = "id,score,closed_at,company,title,url,location,experience,skills";

export async function GET() {
  try {
    const [apps, events, changes] = await Promise.all([
      selectAll<Row>("applications", "select=*"),
      selectAll<{ app_id: number; status: string; at: number }>(
        "application_events", "select=app_id,status,at&order=at"),
      pendingChanges(),
    ]);
    // the jobs the applications point at - and the jobs set online that have
    // no application yet: their score, and for those the details of a row
    const fresh = [...new Set(changes.filter((c) => c.app_id === null && c.job_id).map((c) => c.job_id!))];
    const ids = [...new Set([...apps.map((a) => a.job_id).filter(Boolean) as string[], ...fresh])];
    const scores = new Map<string, JobBits>();
    for (let i = 0; i < ids.length; i += 150) {
      const part = ids.slice(i, i + 150).map((id) => `"${id.replace(/"/g, '\\"')}"`).join(",");
      for (const j of await selectAll<JobBits>(
        "jobs", `select=${JOB_BITS}&id=in.(${encodeURIComponent(part)})`)) {
        scores.set(j.id, j);
      }
    }
    const byApp = new Map<number, { status: string; at: number }[]>();
    for (const e of events) {
      const list = byApp.get(e.app_id);
      if (list) list.push({ status: e.status, at: e.at });
      else byApp.set(e.app_id, [{ status: e.status, at: e.at }]);
    }
    const synced = apps.map((a) => ({
      ...a,
      score: a.job_id ? scores.get(a.job_id)?.score ?? null : null,
      job_closed_at: a.job_id ? scores.get(a.job_id)?.closed_at ?? null : null,
      events: byApp.get(a.id) ?? [],
    }));
    const { apps: out, newJobs } = overlayApplications(synced, changes);
    // A job set online with no history row yet: a row from the job, with a
    // negative id (minus its newest change's) until the laptop makes it a real one.
    for (const list of newJobs) {
      const last = list[list.length - 1], j = scores.get(last.job_id!);
      if (!j) continue;
      const applied = list.find((c) => c.status === "applied");
      out.push({
        id: -last.id, job_id: j.id, company: j.company, title: j.title, url: j.url ?? "",
        location: j.location ?? "", status: last.status, notes: "", applied_at: applied?.at ?? null,
        updated_at: last.at, experience: j.experience ?? null, skills: j.skills ?? null,
        score: j.score, job_closed_at: j.closed_at,
        events: list.map((c) => ({ status: c.status, at: c.at })),
      } as (typeof out)[number]);
    }
    // ORDER BY COALESCE(applied_at, updated_at) DESC
    out.sort((x, y) => (y.applied_at ?? y.updated_at) - (x.applied_at ?? x.updated_at));
    return json({ applications: out, cloud: true });
  } catch (e) { return failed(e); }
}

export function POST() { return refuse(); }
