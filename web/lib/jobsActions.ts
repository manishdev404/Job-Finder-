// What the jobs page asks the server for, and how the answers land in the store.
import * as api from "./api";
import { POSTED_RANGES } from "./labels";
import { useJobs } from "./store";
import type { DateBy, Job } from "./types";

const act = () => useJobs.getState();

let pollTimer: ReturnType<typeof setTimeout> | undefined;

export async function loadState(): Promise<void> {
  let d;
  try { d = await api.getState(); } catch { return; }
  act().loaded(d);
  // A scan started elsewhere (another tab, the timer, before a reload): join
  // its live stream, so this page shows its batch, the companies in it and
  // what it reads and scores, as the tab that pressed Scan does.
  clearTimeout(pollTimer);
  if (d.scanning && !act().scan.watching) {
    act().scanStarted();             // the snapshot, first on the stream, says where it is
    listen(api.followScan(), undefined, 15000);
  }
}

export function stopPolling(): void {
  clearTimeout(pollTimer);
}

export async function loadProfile(): Promise<void> {
  try { act().setProfile(await api.getProfile()); } catch { /* panel stays as is */ }
}

export async function loadSkills(): Promise<void> {
  try { act().setSkills(await api.getSkills()); } catch { /* panel stays as is */ }
}

// The date range is kept in this browser across reloads: which date (posted
// or added) and how far back.
const DAYS_KEY = "jr-posted";
const BY_KEY = "jr-date-by";
export function restoreDays(): void {
  let days = 0;
  let by: DateBy = "posted";
  try {
    days = Number(localStorage.getItem(DAYS_KEY) || 0);
    if (localStorage.getItem(BY_KEY) === "added") by = "added";
  } catch { /* not kept */ }
  if (!POSTED_RANGES.some(([d]) => d === days)) days = 0;
  act().setFilter("days", days);
  act().setFilter("by", by);
}
export function chooseDays(days: number): void {
  try { localStorage.setItem(DAYS_KEY, String(days)); } catch { /* not kept */ }
  act().setFilter("days", days);
}
export function chooseBy(by: DateBy): void {
  try { localStorage.setItem(BY_KEY, by); } catch { /* not kept */ }
  act().setFilter("by", by);
}

// Ids matching the text query, resolved server-side so descriptions are
// searchable without shipping megabytes of them to the browser.
let latestQuery = "";
export async function runSearch(raw: string): Promise<void> {
  const q = raw.trim();
  latestQuery = q;
  if (!q) { act().searched("", null); return; }
  let ids: Set<string> | null = null;
  try {
    const d = await api.searchJobs(q);
    ids = d.ids === null ? null : new Set(d.ids);
  } catch { /* a failed lookup shows everything, not nothing */ }
  if (latestQuery === q) act().searched(q.toLowerCase(), ids);   // not a stale answer
}

// One click walks every company, a batch at a time; the stream reports progress.
export function startScan(onDone: () => void): void {
  act().scanStarted();
  const { days, by } = act().filters;
  listen(api.openScan(days, by), onDone);
}

// One handler for this tab's own scan and for one it joined. retry: how long
// to wait before looking again after the stream drops, so a stream that cannot
// be joined is not asked for in a tight loop.
function listen(es: EventSource, onDone?: () => void, retry = 0): void {
  es.onmessage = (ev) => {
    const d = JSON.parse(ev.data);
    if (d.type === "idle") {             // the scan joined has ended
      es.close();
      act().scanLost();
      loadState();
      return;
    }
    act().scanEvent(d);
    if (d.type === "fetched") {
      loadState();                       // that batch's jobs onto the grid
    } else if (d.type === "done") {
      es.close();
      // reload first so the finale ranks the full board, not just this run's batch
      loadState().then(onDone);
    }
  };
  es.onerror = () => {
    es.close();
    act().scanLost();
    clearTimeout(pollTimer);
    pollTimer = setTimeout(loadState, retry);   // still running: joined again
  };
}

const NOT_RUNNING = "the Job Radar server is not running - start it with ./start.sh, then try again";

// A TypeError from fetch means the request never got through: one retry
// after a network blip before giving up.
async function withRetry<T>(call: () => Promise<T>): Promise<T> {
  try {
    return await call();
  } catch (e) {
    if (!(e instanceof TypeError)) throw e;
  }
  await new Promise((ok) => setTimeout(ok, 1500));
  try {
    return await call();
  } catch (e) {
    throw e instanceof TypeError ? new Error(NOT_RUNNING) : e;
  }
}

export async function saveStatus(job: Job, status: string): Promise<void> {
  const { noteStatus, patchJob } = act();
  noteStatus(job.id, "saving…", true);
  try {
    const done = await withRetry(() => api.setJobStatus(job.id, status));
    patchJob(job.id, { app_status: status });
    // online, the laptop takes the change into Job Radar at its next sync
    const saved = act().mode.cloud ? "saved online, the laptop takes it at its next sync" : "saved to history";
    noteStatus(job.id, done.sheet ? `${saved} · ${done.sheet}` : saved);
  } catch (e) {
    // the dropdown stays at the saved status
    noteStatus(job.id, `not saved: ${(e as Error).message}`);
  }
}
