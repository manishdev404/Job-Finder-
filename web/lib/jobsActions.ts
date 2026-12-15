// What the jobs page asks the server for, and how the answers land in the store.
import * as api from "./api";
import { POSTED_RANGES } from "./labels";
import { useJobs } from "./store";
import type { Job } from "./types";

const act = () => useJobs.getState();

let pollTimer: ReturnType<typeof setTimeout> | undefined;

export async function loadState(): Promise<void> {
  let d;
  try { d = await api.getState(); } catch { return; }
  act().loaded(d);
  // A scan started elsewhere (another tab, the scheduler, before a reload):
  // no live stream here, so refresh every 15s until it finishes. Each refresh
  // adds that batch's jobs to the grid; nothing already shown is removed.
  clearTimeout(pollTimer);
  if (d.scanning && !act().scan.watching) pollTimer = setTimeout(loadState, 15000);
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

// The "Jobs posted in" range is kept in this browser across reloads.
const DAYS_KEY = "jr-posted";
export function restoreDays(): void {
  let days = 0;
  try { days = Number(localStorage.getItem(DAYS_KEY) || 0); } catch { /* not kept */ }
  if (!POSTED_RANGES.some(([d]) => d === days)) days = 0;
  act().setFilter("days", days);
}
export function chooseDays(days: number): void {
  try { localStorage.setItem(DAYS_KEY, String(days)); } catch { /* not kept */ }
  act().setFilter("days", days);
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
  const es = api.openScan(act().filters.days);
  es.onmessage = (ev) => {
    const d = JSON.parse(ev.data);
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
    loadState();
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
    noteStatus(job.id, done.sheet ? `saved to history · ${done.sheet}` : "saved to history");
  } catch (e) {
    // the dropdown stays at the saved status
    noteStatus(job.id, `not saved: ${(e as Error).message}`);
  }
}
