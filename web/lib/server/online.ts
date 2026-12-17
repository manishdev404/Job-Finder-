// Server-only: a status set on the online copy. Only the three that go to the
// Google Sheet (Applied, Add to sheet draft, Add to sheet Sapna) are taken.
// Each is recorded in Supabase's status_changes - the laptop takes it into
// jobradar.db at its next sync (jobradar/cloud.py take_online) - and sent to
// the Google Sheet at once, so the sheet does not wait for the laptop.
import { ONLINE_STATUSES } from "../labels";
import { insert, meta, Refused, selectAll } from "./cloud";
import { type Change, statusNow } from "./pending";
import { entry, record, type SheetApp, type SheetJob } from "./sheet";

const CHANGE_COLS = "select=id,job_id,app_id,status,at";

// Status changes made online that the laptop has not taken yet, oldest first.
// None when Supabase has no status_changes table yet (schema.sql not run
// again): the pages then show the synced statuses, as before.
export async function pendingChanges(): Promise<Change[]> {
  try {
    return await selectAll<Change>("status_changes", `${CHANGE_COLS}&taken_at=is.null&order=at,id`);
  } catch (e) {
    if (/status_changes: (404|4\d\d .*(does not exist|schema cache))/.test((e as Error).message)) return [];
    throw e;
  }
}

type AppRow = SheetApp & { id: number; job_id: string | null; status: string; updated_at: number };
type JobRow = SheetJob & { id: string; company: string };

const JOB_COLS = "id,company,title,url,location,description,skills,experience,work_mode," +
  "years_min,years_max,score,breakdown";

// Set `status` on a job (jobs page) or a History row (appId). A History row
// that exists only online so far has a negative id: minus its change's id.
export async function setOnline(to: { jobId?: string; appId?: number; status: string }) {
  const { status } = to;
  if (!ONLINE_STATUSES.includes(status)) {
    throw new Refused("Online, a status can only be set to Applied, Add to sheet draft or Add to sheet Sapna.");
  }
  let jobId = to.jobId ?? null;
  let app: AppRow | null = null;
  if (to.appId !== undefined && to.appId < 0) {
    const [c] = await selectAll<Change>("status_changes", `${CHANGE_COLS}&id=eq.${-to.appId}`);
    if (!c?.job_id) throw new Refused("no such application", 404);
    jobId = c.job_id;
  } else if (to.appId !== undefined) {
    [app] = await selectAll<AppRow>("applications", `select=*&id=eq.${to.appId}`);
    if (!app) throw new Refused("no such application", 404);
    jobId = app.job_id;
  }
  let job: JobRow | null = null;
  if (jobId) {
    // eq. takes the value as is: double quotes would be part of it (they only
    // group values inside in.(...) and or=(...)), and then nothing matches.
    const id = encodeURIComponent(jobId);
    [job] = await selectAll<JobRow>("jobs", `select=${JOB_COLS}&id=eq.${id}`);
    if (!app) {
      // the job's application, the newest when there are several
      const apps = await selectAll<AppRow>("applications", `select=*&job_id=eq.${id}`);
      app = apps.sort((a, b) => b.updated_at - a.updated_at)[0] ?? null;
    }
  }
  if (!app && !job) throw new Refused("no such job", 404);

  // what it is now: the synced status, or a newer one set online
  const was = statusNow(await pendingChanges(), app, jobId);
  if (was === status) return { id: app?.id ?? 0, status, sheet: "" };

  // Recorded first: the sheet gets a row only for a change Job Radar will take in.
  await insert("status_changes", {
    job_id: jobId, app_id: app?.id ?? null, status, at: Date.now() / 1000,
  });

  // The row as the laptop would write it: the application's details, else
  // the job's (a job with no history yet), and your skills for the remark.
  const mine = (await meta<{ my_skills?: string[] }>("state"))?.my_skills ?? [];
  const snapshot: SheetApp = app ?? {
    company: job!.company, title: job!.title, url: job!.url, location: job!.location,
    experience: job!.experience, skills: job!.skills,
  };
  const sheet = await record(entry(snapshot, job, mine, status));
  return { id: app?.id ?? 0, status, sheet };
}
