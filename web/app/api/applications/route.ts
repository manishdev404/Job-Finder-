// Application history from Supabase, shaped like server.py /api/applications.
import { failed, json, refuse, selectAll } from "@/lib/server/cloud";
import type { Application } from "@/lib/types";

export const dynamic = "force-dynamic";

type Row = Application & { updated_at: number };

export async function GET() {
  try {
    const [apps, events] = await Promise.all([
      selectAll<Row>("applications", "select=*"),
      selectAll<{ app_id: number; status: string; at: number }>(
        "application_events", "select=app_id,status,at&order=at"),
    ]);
    // the score of each job an application points at
    const ids = [...new Set(apps.map((a) => a.job_id).filter(Boolean))] as string[];
    const scores = new Map<string, { score: number | null; closed_at: number | null }>();
    for (let i = 0; i < ids.length; i += 150) {
      const part = ids.slice(i, i + 150).map((id) => `"${id.replace(/"/g, '\\"')}"`).join(",");
      for (const j of await selectAll<{ id: string; score: number | null; closed_at: number | null }>(
        "jobs", `select=id,score,closed_at&id=in.(${encodeURIComponent(part)})`)) {
        scores.set(j.id, j);
      }
    }
    const byApp = new Map<number, { status: string; at: number }[]>();
    for (const e of events) {
      const list = byApp.get(e.app_id);
      if (list) list.push({ status: e.status, at: e.at });
      else byApp.set(e.app_id, [{ status: e.status, at: e.at }]);
    }
    const out = apps.map((a) => ({
      ...a,
      score: a.job_id ? scores.get(a.job_id)?.score ?? null : null,
      job_closed_at: a.job_id ? scores.get(a.job_id)?.closed_at ?? null : null,
      events: byApp.get(a.id) ?? [],
    }));
    // ORDER BY COALESCE(applied_at, updated_at) DESC
    out.sort((x, y) => (y.applied_at ?? y.updated_at) - (x.applied_at ?? x.updated_at));
    return json({ applications: out, cloud: true });
  } catch (e) { return failed(e); }
}

export function POST() { return refuse(); }
