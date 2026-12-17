// The jobs page's state in one Zustand store.
//
// Three kinds of state live here: what the server sent (jobs, stats, crawls,
// whether a scan is running), what you picked (filters, the selected job), and
// this tab's live scan. Components change state only through the actions below.
import { create } from "zustand";
import { dateOf, hasScore } from "./format";
import type { Crawl, DateBy, Job, Profile, ScanEvent, SkillsResponse, StateResponse, Stats } from "./types";

export type Filters = {
  q: string; min: number; company: string; status: string; role: string;
  // one date range at a time: `days` back (0 = any time) on the date `by` names
  days: number; by: DateBy;
};

export type ScanState = {
  watching: boolean;   // this tab has the scan's event stream open
  startedAt: number;   // ms, in this tab
  batch: { index: number; count: number; first: number; last: number; total?: number } | null;
  read: number;        // companies read so far in this batch
  fill: number;        // progress bar, 0-100
  newJobs: number;
  checked: number | null;
  due: number | null;
  lanes: { slow: number; moved: number } | null;            // the fast/slow queues
  details: { line: string; errors: [string, number][] } | null; // what reading the postings found
  note: string;        // the scan's latest word for the grid note
  alert: string;       // rate limited / error: stays until the next scan
  looking: { company: string; title: string; score: string } | null;
  highlight: { company?: string; id?: string } | null;      // tiles lit on the grid
  scoredId: string | null;   // the job just scored: its checks are shown
  elapsed: number | null;    // seconds, once done
  done: boolean;
};

const SCAN_IDLE: ScanState = {
  watching: false, startedAt: 0, batch: null, read: 0, fill: 0, newJobs: 0, checked: null, due: null,
  lanes: null, details: null, note: "", alert: "", looking: null, highlight: null,
  scoredId: null, elapsed: null, done: false,
};

export type StatusNote = { id: string; text: string; busy: boolean };

type JobsState = {
  // from the server
  jobs: Job[];
  stats: Stats | null;
  crawls: Crawl[];
  scoringOn: boolean;
  server: { scanning: boolean; days: number; by: DateBy; started: number };
  // where this page runs: the laptop (with Supabase set up or not) or online
  mode: { cloud: boolean; sync: boolean; syncedAt: number | null };
  profile: Profile | null;
  skills: SkillsResponse | null;
  // what you picked
  filters: Filters;
  searchIds: Set<string> | null;   // ids matching the text search; null = no search
  selectedId: string | null;
  statusNote: StatusNote | null;
  // this tab's live scan
  scan: ScanState;

  loaded: (d: StateResponse) => void;
  setProfile: (p: Profile) => void;
  setSkills: (s: SkillsResponse) => void;
  setFilter: <K extends keyof Filters>(key: K, value: Filters[K]) => void;
  searched: (q: string, ids: Set<string> | null) => void;
  select: (id: string | null) => void;
  patchJob: (id: string, patch: Partial<Job>) => void;
  noteStatus: (id: string, text: string, busy?: boolean) => void;
  scanStarted: () => void;
  scanEvent: (d: ScanEvent) => void;
  scanLost: () => void;
};

// A reload hands back every job as a new object. Keep the old object for a
// job that did not change, so its tile (and its logo) is not re-rendered.
function share(prev: Job[], next: Job[]): Job[] {
  const old = new Map(prev.map((j) => [j.id, j]));
  return next.map((j) => {
    const o = old.get(j.id);
    return o && JSON.stringify(o) === JSON.stringify(j) ? o : j;
  });
}

function scoreStats(jobs: Job[]) {
  const scored = jobs.filter(hasScore);
  return {
    checked: scored.length, total: jobs.length,
    would_hire: scored.filter((j) => (j.score ?? 0) >= 6).length,
    avg: scored.length ? scored.reduce((a, j) => a + (j.score ?? 0), 0) / scored.length / 10 : 0,
  };
}

// Share of the scan's companies read: every earlier batch, and this batch's read ones.
function fillOf(b: ScanState["batch"], read: number): number {
  if (!b) return 0;
  const size = Math.max(1, b.last - b.first + 1);
  const done = Math.min(read, size);
  return Math.round((b.total ? (b.first - 1 + done) / b.total : (b.index - 1 + done / size) / b.count) * 100);
}

// One scan event -> the state it changes.
function onScanEvent(s: JobsState, d: ScanEvent): Partial<JobsState> {
  const scan: ScanState = { ...s.scan };
  const where = d.batches > 1 ? `batch ${d.batch}/${d.batches}: ` : "";
  switch (d.type) {
    case "fetch":
      scan.looking = { company: d.company, title: d.error ? "fetch failed" : `${d.count} open`, score: "" };
      scan.highlight = { company: d.company };
      if (d.company !== "discovery") {            // the search sites, not a company of the batch
        scan.read += 1;
        scan.fill = fillOf(scan.batch, scan.read);
      }
      break;
    case "batch": {
      const first = d.first ?? (d.index - 1) * 50 + 1;
      const last = d.last ?? first + d.companies - 1;
      scan.batch = { index: d.index, count: d.count, first, last, total: d.total };
      scan.read = 0;
      scan.fill = fillOf(scan.batch, 0);
      scan.looking = { company: `batch ${d.index} of ${d.count}`, title: `companies ${first}–${last}`, score: "" };
      break;
    }
    case "fetched":
      scan.note = `${where}${d.new} new · ${d.closed} closed · ${d.total} kept`;
      scan.newJobs += d.new || 0;
      if (d.due !== undefined) { scan.checked = d.checked; scan.due = d.due; }
      break;
    case "scoring":
      scan.note = `${where}scoring ${d.count} of ${d.backlog} unscored`;
      break;
    case "looking":
      scan.highlight = { id: d.id };
      scan.looking = { company: d.company, title: d.title, score: "…" };
      break;
    case "scored": {
      scan.looking = { company: "", title: "", ...(scan.looking || {}), score: (d.score / 10).toFixed(2) };
      scan.scoredId = d.id;
      const jobs = s.jobs.map((j) => (j.id === d.id
        ? { ...j, score: d.score, reason: d.reason, breakdown: d.breakdown || {} } : j));
      return { scan, jobs, stats: { ...(s.stats as Stats), ...scoreStats(jobs) } };
    }
    case "lanes":
      scan.lanes = { slow: d.slow, moved: d.moved };
      break;
    case "details":
      scan.details = { line: d.line, errors: d.errors || [] };
      break;
    case "throttled":
      scan.alert = `rate limited after ${d.scored} — press Scan again to continue`;
      break;
    case "error":
      scan.alert = d.message;
      break;
    case "snapshot": {
      // Joined a running scan (a reload, another tab, the timer's): replay
      // the last event of each kind in the order they came, then the counts
      // no single event holds. The page then looks as the starting tab's does.
      let at: JobsState = { ...s, scan: { ...SCAN_IDLE, watching: true, startedAt: d.started * 1000 } };
      for (const e of d.events || []) at = { ...at, ...onScanEvent(at, e) };
      const joined: ScanState = { ...at.scan, read: d.read, newJobs: d.new_jobs };
      joined.fill = fillOf(joined.batch, joined.read);
      return { scan: joined, jobs: at.jobs, stats: at.stats };
    }
    case "done":
      Object.assign(scan, { watching: false, done: true, elapsed: d.elapsed, fill: 100, note: "",
                            looking: null, highlight: null, scoredId: null });
      break;
    default:
      return {};
  }
  return { scan };
}

export const useJobs = create<JobsState>()((set) => ({
  jobs: [],
  stats: null,
  crawls: [],
  scoringOn: true,
  server: { scanning: false, days: 0, by: "posted", started: 0 },
  mode: { cloud: false, sync: false, syncedAt: null },
  profile: null,
  skills: null,

  filters: { q: "", days: 0, by: "posted", min: 0, company: "", status: "", role: "" },
  searchIds: null,
  selectedId: null,
  statusNote: null,

  scan: SCAN_IDLE,

  loaded: (d) => set((s) => {
    const server = { scanning: !!d.scanning, days: d.scan_days || 0,
                     by: (d.scan_by === "added" ? "added" : "posted") as DateBy, started: d.scan_started || 0 };
    // a scan running elsewhere finished since the last look
    const finished = s.server.scanning && !server.scanning && !s.scan.watching;
    return {
      jobs: share(s.jobs, d.jobs || []),
      stats: d.stats,
      crawls: d.crawls || [],
      scoringOn: d.scoring !== false,
      server,
      mode: { cloud: !!d.cloud, sync: !!d.sync, syncedAt: d.synced_at ?? null },
      // a scan started elsewhere locks the range to the one it was started with
      filters: server.scanning && !s.scan.watching
        ? { ...s.filters, days: server.days, by: server.by } : s.filters,
      scan: finished ? { ...s.scan, done: true, fill: 100 } : s.scan,
    };
  }),
  setProfile: (profile) => set({ profile }),
  setSkills: (skills) => set({ skills }),
  setFilter: (key, value) => set((s) => (s.filters[key] === value ? {} : { filters: { ...s.filters, [key]: value } })),
  // the text and its matches land together, so the grid never filters by a
  // new query with the last query's results
  searched: (q, searchIds) => set((s) => ({ filters: { ...s.filters, q }, searchIds })),
  select: (selectedId) => set({ selectedId }),
  patchJob: (id, patch) => set((s) => ({ jobs: s.jobs.map((j) => (j.id === id ? { ...j, ...patch } : j)) })),
  noteStatus: (id, text, busy = false) => set({ statusNote: { id, text, busy } }),
  scanStarted: () => set({ scan: { ...SCAN_IDLE, watching: true, startedAt: Date.now() } }),
  scanEvent: (d) => set((s) => onScanEvent(s, d)),
  scanLost: () => set((s) => ({
    scan: { ...s.scan, watching: false, looking: null, highlight: null, scoredId: null },
  })),
}));

// --- derived state: pure functions of the state ------------------------------

const now = () => Date.now() / 1000;

export const isLocked = (s: Pick<JobsState, "scan" | "server">) => s.scan.watching || s.server.scanning;

export function statusMatches(job: Job, want: string): boolean {
  const st = job.app_status && job.app_status !== "not_applied" ? job.app_status : "";
  if (!want) return true;
  if (want === "none") return !st;
  if (want === "any") return !!st;
  return st === want;
}

function matches(job: Job, f: Filters, searchIds: Set<string> | null): boolean {
  // the date range first: everything else only looks at jobs inside it
  if (f.days && now() - dateOf(job, f.by) > f.days * 86400) return false;
  if (f.company && job.company !== f.company) return false;
  if (f.min && (!hasScore(job) || (job.score as number) < f.min)) return false;
  if (f.q && searchIds && !searchIds.has(job.id)) return false;
  if (!statusMatches(job, f.status)) return false;
  if (f.role && job.role !== f.role) return false;
  return true;
}

// Grid order: jobs still to act on first; then, toward the bottom: saved to the
// sheet (draft, Sapna's) and asked for referral, in process (and the stages
// after it), got referral, applied, AI applied, expired, withdrawn, rejected,
// over experience. The server's order (best first, mixed across companies) is
// kept inside each group.
const GRID_GROUP: Record<string, number> = {
  sheet_draft: 1, sheet_sapna: 1, referral_asked: 1,
  in_process: 2, contacted: 2, assessment: 2, interview: 2, offer: 2,
  referral_got: 3, applied: 4, ai_applied: 4, expired: 6, withdrawn: 7, rejected: 8,
  over_exp: 9,                          // ai_applied: an old AI apply, sorted with applied
};
const gridGroup = (job: Job) => GRID_GROUP[job.app_status || ""] || 0;

// The jobs the grid shows, in order.
export function visibleJobs(jobs: Job[], filters: Filters, searchIds: Set<string> | null): Job[] {
  const groups: Job[][] = Array.from({ length: 10 }, () => []);
  for (const j of jobs) groups[gridGroup(j)].push(j);
  return groups.flat().filter((j) => matches(j, filters, searchIds));
}

// Any filter narrowing the grid - the date range included.
export const isFiltered = (f: Filters) => !!(f.q || f.days || f.min || f.company || f.status || f.role);

export const jobById = (jobs: Job[], id: string | null) => (id ? jobs.find((j) => j.id === id) || null : null);

// Whose checks the panel shows: the job just scored while a scan runs, else
// the selected one, else the first scored.
export function checksJob(s: Pick<JobsState, "jobs" | "scan" | "selectedId">): Job | null {
  return jobById(s.jobs, s.scan.watching ? s.scan.scoredId : null) || jobById(s.jobs, s.selectedId)
    || s.jobs.find(hasScore) || null;
}

// Lists sort by score plus the role's bonus (frontend -1), then role priority.
export function rankCmp(a: Job, b: Job): number {
  return ((b.score ?? 0) + (b.role_bonus || 0)) - ((a.score ?? 0) + (a.role_bonus || 0)) ||
         (a.role_rank || 9) - (b.role_rank || 9);
}

export function topJobs(jobs: Job[], n = 5): Job[] {
  return jobs.filter(hasScore).sort(rankCmp).slice(0, n);
}
