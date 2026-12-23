"use client";
import { useEffect, useState } from "react";
import * as api from "@/lib/api";
import { chooseBy, chooseDays, loadState, startScan } from "@/lib/jobsActions";
import { clock } from "@/lib/format";
import type { SyncStatus } from "@/lib/types";
import { DATE_BY, POSTED_RANGES } from "@/lib/labels";
import { isLocked, useJobs } from "@/lib/store";

// One time range for both: the jobs shown, and what a Scan scores. Locked
// while a scan runs, also after a reload, until it is done.
export function ScanRow({ onDone }: { onDone: () => void }) {
  const scan = useJobs((s) => s.scan);
  const server = useJobs((s) => s.server);
  const days = useJobs((s) => s.filters.days);
  const by = useJobs((s) => s.filters.by);
  const mode = useJobs((s) => s.mode);
  const locked = isLocked({ scan, server });
  const range = POSTED_RANGES.find(([d]) => d === days)?.[1] || "";
  const started = scan.watching ? scan.startedAt / 1000 : server.started;

  if (mode.cloud) {
    return (
      <div className="scanrow">
        <DateRange locked={false} />
        <span className="sr-status">
          Online copy{mode.syncedAt ? ` · last synced from the laptop ${clock(mode.syncedAt)}` : ""}
          {" "}· here a job can be set to Applied or added to the sheet; scanning and every other
          change happen in Job Radar on the laptop
        </span>
      </div>
    );
  }

  return (
    <div className="scanrow">
      <DateRange locked={locked} />
      <button className="scanbtn" disabled={locked} onClick={() => startScan(onDone)}>
        {scan.watching && scan.batch ? `Scanning ${scan.batch.index}/${scan.batch.count}…`
          : locked ? "Scanning…" : "Scan"}
      </button>
      <span className="sr-status" aria-live="polite">
        {locked && <>Scanning jobs {by} in <b>{range}</b>
          {started ? ` · started ${clock(started)}` : ""} · the range unlocks when the scan is done</>}
      </span>
      {mode.sync && <SyncButtons scanning={locked} />}
    </div>
  );
}

// "Jobs [posted | added] in [range]": one date range at a time, on the date
// the switch names. Checked before every other filter, and a Scan scores only
// the jobs inside it.
function DateRange({ locked }: { locked: boolean }) {
  const days = useJobs((s) => s.filters.days);
  const by = useJobs((s) => s.filters.by);
  return (
    <>
      <span className="sr-label">Jobs</span>
      <span className="seg" role="group" aria-label="Which date the range looks at">
        {DATE_BY.map(([b, label, title]) => (
          <button key={b} type="button" className={by === b ? "on" : ""} aria-pressed={by === b}
                  disabled={locked} title={title} onClick={() => chooseBy(b)}>{label}</button>
        ))}
      </span>
      <label htmlFor="posted" className="sr-label">in</label>
      <select id="posted" className="sel" value={days} disabled={locked}
              onChange={(e) => chooseDays(Number(e.target.value))}>
        {POSTED_RANGES.map(([d, label]) => <option key={d} value={d}>{label}</option>)}
      </select>
    </>
  );
}

// Copy to Supabase (the online copy). Scans push jobs by themselves; these
// push whatever is still waiting: new companies, or changes a failed push left.
// Sync job status brings in the statuses set on the online copy (Applied, Add
// to sheet draft, Add to sheet Sapna). It is a jobs sync, which takes them in
// first, then pushes, so the online page shows them from jobradar.db after.
type SyncWhat = "companies" | "jobs" | "status";

function SyncButtons({ scanning }: { scanning: boolean }) {
  const [st, setSt] = useState<SyncStatus | null>(null);
  const [busy, setBusy] = useState<"" | SyncWhat>("");
  const [note, setNote] = useState("");

  const jobCount = useJobs((s) => s.jobs.length);
  const refresh = () => api.getSyncStatus().then(setSt).catch(() => {});
  useEffect(() => { refresh(); }, [scanning, jobCount]);   // again when a scan ends or a job is added

  const run = async (what: SyncWhat) => {
    setBusy(what);
    setNote("");
    try {
      const { synced } = await api.runSync(what === "companies" ? "companies" : "jobs");
      // "online": how many statuses set online it took in; the rest are rows sent
      const taken = typeof synced.online === "number" ? synced.online : 0;
      const sent = Object.entries(synced).reduce<number>((a, [k, v]) =>
        k === "online" ? a : a + (typeof v === "number" ? v : v.pushed + v.deleted), 0);
      const parts = [
        taken ? `${taken} job status${taken > 1 ? "es" : ""} from the online copy now here`
          : what === "status" ? "no new job status waiting online" : "",
        sent ? `${sent} rows sent to Supabase` : what === "status" ? "" : "Supabase was already up to date",
      ];
      setNote(parts.filter(Boolean).join(" · "));
      if (what !== "companies") loadState();         // the jobs again, with their statuses
    } catch (e) {
      setNote(`sync failed: ${(e as Error).message}`);
    } finally {
      setBusy("");
      refresh();
    }
  };

  const waiting = (n?: number) => (n ? ` (${n})` : "");
  const off = !!busy || st?.running;
  return (
    <span className="syncbtns">
      <button className="navbtn" disabled={off} onClick={() => run("companies")}
              title="Send new and changed companies to Supabase">
        {busy === "companies" ? "Syncing…" : `Sync companies${waiting(st?.pending?.companies)}`}
      </button>
      <button className="navbtn" disabled={off} onClick={() => run("jobs")}
              title="Send new and changed jobs and your application history to Supabase. Scans do this by themselves.">
        {busy === "jobs" ? "Syncing…" : `Sync jobs${waiting(st?.pending?.jobs)}`}
      </button>
      <button className="navbtn" disabled={off} onClick={() => run("status")}
              title="Bring the statuses you set on the online copy (Applied, Add to sheet draft, Add to sheet Sapna) into Job Radar here. A status you changed here after it stays.">
        {busy === "status" ? "Syncing…" : `Sync job status${waiting(st?.online)}`}
      </button>
      <span className={note.startsWith("sync failed") || (!note && st?.error) ? "sr-status bad" : "sr-status"}>
        {note || (st?.error ? `last sync failed: ${st.error}` : "")}
      </span>
    </span>
  );
}

// Progress of the scan: one click walks every company, a batch at a time.
// Jobs from earlier batches (and earlier scans) stay on the grid.
export function BatchBar() {
  const sc = useJobs((s) => s.scan);
  const server = useJobs((s) => s.server);
  const jobCount = useJobs((s) => s.jobs.length);
  const elsewhere = server.scanning && !sc.watching;      // another tab, the scheduler, a reload
  if (!(sc.watching || elsewhere || sc.done || sc.batch)) return null;

  // e.g. batch 22 of 40 is companies 1051–1100 of 2000, 23 of its 50 read so far
  const b = sc.batch;
  const size = b ? b.last - b.first + 1 : 0;
  const read = Math.min(sc.read, size);
  const label = sc.watching && b ? `Batch ${b.index} of ${b.count}`
    : elsewhere ? "Scan running" : sc.watching ? "Starting scan" : sc.done ? "Scan complete" : "";
  const where = sc.details ? `· ${sc.details.line}`
    : sc.watching && b ? `· companies ${b.first}–${b.last}` + (b.total ? ` of ${b.total}` : "") +
      ` · ${read} of ${size} read in this batch`
    : elsewhere ? "· new jobs appear here batch by batch" : "";
  // counted as each company is read, not only when a batch is saved
  const checked = b ? b.first - 1 + read : sc.checked;
  let kept = "";
  if (elsewhere) {
    kept = `${jobCount} jobs so far`;
  } else if (sc.watching || sc.done) {
    kept = `${sc.newJobs} new jobs added this scan` +
      (sc.due !== null ? ` · ${checked} of ${sc.due} companies checked` : "");
    // slow careers sites read in their own queue, so the fast ones never wait
    if (sc.lanes && sc.lanes.slow) {
      kept += ` · slow queue: ${sc.lanes.slow} sites` +
        (sc.lanes.moved ? ` (${sc.lanes.moved} timed out in the fast queue)` : "");
    }
  }

  return (
    <div className="batchbar">
      <div className="bb-text">
        <b>{label}</b>{" "}
        <span title={sc.details ? sc.details.errors.map(([why, n]) => `${why} ×${n}`).join("\n") : ""}>{where}</span>
        <span className="bb-kept">{kept}</span>
      </div>
      <div className="bb-track"><i style={{ width: `${sc.fill}%` }} /></div>
    </div>
  );
}
