// Server-only: the Google Sheet row for a status set on the online copy. The
// same row jobradar/sheet.py writes from the laptop, sent to the same Apps
// Script (docs/sheet-sync.gs), so a job reads alike whichever side sent it.
// Needs JOBRADAR_SHEET_URL and JOBRADAR_SHEET_TOKEN in Vercel, as in .env.
//
// No imports: tests/online_check.js compiles this file on its own. Keep it in
// step with sheet.py; that check runs both on the same job.

// Job Radar status -> the tab's "Current Status" text, as its dropdown spells it.
export const STATUS_TEXT: Record<string, string> = {
  sheet_draft: "H Draft",
  sheet_sapna: "Sapna need to apply",
  applied: "B Application Submitted",
};
// What a draft may replace in a row already there: no status, or the other draft.
const DRAFTS = ["", STATUS_TEXT.sheet_draft, STATUS_TEXT.sheet_sapna];

export type SheetApp = {
  company?: string | null; title?: string | null; url?: string | null; location?: string | null;
  notes?: string | null; applied_at?: number | null; skills?: string | null; experience?: string | null;
};
export type SheetJob = {
  url?: string | null; title?: string | null; location?: string | null; description?: string | null;
  skills?: string | null; experience?: string | null; work_mode?: string | null;
  years_min?: number | null; years_max?: number | null; score?: number | null;
  breakdown?: Record<string, number> | string | null;
};
export type SheetRow = {
  company: string; title: string; role: string; ref: string; url: string;
  status: string; notes: string; date: string; over?: string[];
};

// --- what goes in the row (sheet.py) -------------------------------------------------------

// "Job ID: 52921", "Req ID: R-1234", "Requisition ID 2027270", "Job Code: 14508"
const REF_TEXT = new RegExp(
  "\\b(?:job|req|requisition|job requisition|reference|ref)\\.?[ \\t]*" +
  "(?:id|no\\.?|number|code|#)[ \\t]*[:#\\-]?[ \\t]*([A-Z]{0,4}[-_]?\\d[\\w\\-]{2,20})", "i");
// Boards whose link carries the ID the posting itself shows.
const REF_URL = [
  /myworkdayjobs\.com\/.*\/job\/[^?#]*_([A-Za-z]*-?\d[\w-]*?)(?:\/apply)?\/?(?:[?#]|$)/,
  /oraclecloud\.com\/.*\/job\/(\d+)/,
  /\.keka\.com\/careers\/jobdetails\/(\d+)/,
];

export function jobRef(url: string, description = ""): string {
  const m = REF_TEXT.exec(description || "");
  if (m) return m[1].replace(/^[-_]+|[-_]+$/g, "");
  for (const pat of REF_URL) {
    const u = pat.exec(url || "");
    if (u) return u[1];
  }
  return "";
}

const SHORT: Record<string, string> = { javascript: "JS", typescript: "TS", "node.js": "Node", "express.js": "Express" };
const COUNTRY = new Set(["india", "in", "ind"]);
const MODE: Record<string, string> = {
  hybrid: "Hybrid", remote: "Remote", onsite: "WFO", "on-site": "WFO", "on site": "WFO", office: "WFO",
};

// Your skills the job names, in its order ("JS+React+Node+Java"); the job's
// own first few when none of yours are there. (sheet.py also reads skills out
// of the description when the job lists none; online the description is not
// loaded, so such a job gets no skills part.)
function skills(job: SheetJob, app: SheetApp, mine: string[], limit = 4): string {
  const listed = job.skills || app.skills || "";
  const theirs = listed.split(",").map((s) => s.trim()).filter(Boolean);
  const yours = new Map(mine.map((s) => [s.toLowerCase(), s]));
  const matched = theirs.filter((s) => yours.has(s.toLowerCase())).map((s) => yours.get(s.toLowerCase())!);
  const picked = matched.length ? matched : theirs;
  return picked.slice(0, limit).map((s) => SHORT[s.toLowerCase()] || s).join("+");
}

// "India - Bengaluru" + "hybrid" -> "Bengaluru Hybrid".
export function place(location: string, mode: string): string {
  const parts = (location || "").split(/[,;|/()-]/).map((p) => p.trim()).filter(Boolean);
  const city = parts.find((p) => !COUNTRY.has(p.toLowerCase())) ?? parts[0] ?? "";
  let how = MODE[(mode || "").trim().toLowerCase()] || "";
  if (how.toLowerCase() === city.toLowerCase()) how = "";      // "Remote" + remote
  return [city, how].filter(Boolean).join(" ");
}

function experience(job: SheetJob, app: SheetApp): string {
  const lo = job.years_min, hi = job.years_max;
  if (lo !== null && lo !== undefined && hi !== null && hi !== undefined && hi !== lo) return `${lo}-${hi} yrs`;
  if (lo !== null && lo !== undefined) return lo === 0 ? "fresher (0 yrs)" : `${lo}+ yrs`;
  const label = job.experience || app.experience || "";
  return label === "not stated" ? "" : label;
}

// The skills part of the match score: the resume-vs-posting fit an ATS looks
// at; the overall score (0-10) when there is no breakdown.
function ats(job: SheetJob): string {
  let fit: number | undefined;
  try {
    const b = typeof job.breakdown === "string" ? JSON.parse(job.breakdown || "{}") : job.breakdown || {};
    fit = typeof b?.skills === "number" ? b.skills : undefined;
  } catch { fit = undefined; }
  if (fit !== undefined) return `ATS ${Math.round(fit)}%`;
  return job.score !== null && job.score !== undefined ? `ATS ${job.score * 10}%` : "";
}

// The day, in India, of a Unix time: "2026-11-16". Vercel runs in UTC.
function istDay(at: number): string {
  return new Date(at * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

// The sheet row for a status set on a job: its application when it has one,
// else the job itself, as the laptop would snapshot it.
export function entry(app: SheetApp, job: SheetJob | null, mine: string[], status: string): SheetRow {
  const j = job || {};
  const ref = jobRef(app.url || j.url || "", j.description || "");
  let title = app.title || "";
  if (ref && !title.includes(ref)) title = `${title}  ID: ${ref}`;
  const remark = [ats(j), experience(j, app), skills(j, app, mine),
    place(app.location || j.location || "", j.work_mode || "")];
  if (app.notes) remark.push(app.notes);
  const row: SheetRow = {
    company: app.company || "",
    title,
    role: app.title || "",       // without the ID: finds a row typed by hand
    ref,                          // finds the posting under another link
    url: app.url || "",
    status: STATUS_TEXT[status],
    notes: remark.filter(Boolean).join(" | "),
    // a draft has none: the sheet dates it the day it is saved
    date: app.applied_at ? istDay(app.applied_at) : "",
  };
  if (status !== "applied") row.over = [...DRAFTS];
  return row;
}

// --- sending (sheet.py record) ---------------------------------------------------------------

const setting = (name: string) => (process.env[name] || "").trim().replace(/^["']|["']$/g, "").trim();

async function post(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  // Apps Script answers a POST with a redirect to the result, which fetch
  // follows as a GET - the way the script expects.
  const r = await fetch(setting("JOBRADAR_SHEET_URL"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, token: setting("JOBRADAR_SHEET_TOKEN") }),
    signal: AbortSignal.timeout(25000),
    cache: "no-store",
  });
  if (!r.ok) throw new Error(`the sheet script answered ${r.status}`);
  const text = await r.text();
  let out: Record<string, unknown>;
  try {
    out = JSON.parse(text);
  } catch {
    // a sign-in page (deployment access not "Anyone") or Google's error page
    const title = /<title>([\s\S]*?)<\/title>/i.exec(text);
    throw new Error("the sheet script answered with a web page" + (title ? ` (${title[1].trim().slice(0, 80)})` : ""));
  }
  if (!out.ok) throw new Error(String(out.error || "the sheet script refused it"));
  return out;
}

// The script version that knows drafts; an older one would file a draft as applied.
const VERSION = 2;
let scriptOk = false;

// Add the row to the sheet, or move the job's row there to the row's status.
// Says what was done; never throws - the status is saved either way.
export async function record(row: SheetRow): Promise<string> {
  if (!setting("JOBRADAR_SHEET_URL") || !setting("JOBRADAR_SHEET_TOKEN")) {
    return "Google Sheet not updated: set JOBRADAR_SHEET_URL and JOBRADAR_SHEET_TOKEN in Vercel";
  }
  try {
    if (row.over && !scriptOk) {
      scriptOk = Number((await post({ ping: true })).version || 1) >= VERSION;
      if (!scriptOk) {
        return "Google Sheet not updated: its script is the old one, which would file this as applied - " +
          "paste docs/sheet-sync.gs into it and deploy a new version";
      }
    }
    const out = await post(row);
    const now = row.status, was = String(out.was || "").trim();
    switch (out.action) {
      case "added": return `added to Google Sheet as ${now}`;
      case "updated": return was && was !== now ? `Google Sheet: ${was} → ${now}` : "updated in Google Sheet";
      case "already": return `already in Google Sheet as ${now}`;
      case "kept": return `Google Sheet kept at ${was}, not moved back to ${now}`;
      default: return "sent to Google Sheet";
    }
  } catch (e) {
    return `Google Sheet not updated: ${(e as Error).message}`;
  }
}
