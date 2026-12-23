"use client";
import { useEffect, useState } from "react";
import * as api from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { loadState } from "@/lib/jobsActions";
import { statusLabel } from "@/lib/labels";
import { useJobs } from "@/lib/store";
import type { AddJobResult } from "@/lib/types";

// The statuses a job can be added with: each also writes its row in the Google Sheet.
const ADD_STATUSES = ["sheet_sapna", "sheet_draft", "applied"];

// Add job (laptop only): paste a job's link; Job Radar reads the posting,
// adds its company to the list when it is new, and saves the job - with a
// status, when one is picked, which also goes to the Google Sheet.
export function AddJob() {
  const cloud = useJobs((s) => s.mode.cloud);
  const loaded = useJobs((s) => s.stats !== null);
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<AddJobResult | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy]);

  if (!loaded || cloud) return null;      // online, nothing is read or added

  const run = async () => {
    setBusy(true);
    setError("");
    setResult(null);
    setStep("Starting…");
    try {
      const { task } = await api.addJob(url, status);
      for (;;) {
        await new Promise((r) => setTimeout(r, 1000));
        const p = await api.addJobProgress(task);
        setStep(p.step);
        if (!p.done) continue;
        if (p.error || !p.result) throw new Error(p.error || "nothing came back");
        setResult(p.result);
        setUrl("");
        await loadState();
        useJobs.getState().select(p.result.job.id);
        break;
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button className="navbtn" aria-expanded={open} onClick={() => setOpen(!open)}>+ Add job</button>
      {open && (
        <div className="addjob-pop" role="dialog" aria-label="Add a job by its link">
          <label htmlFor="addjob-url" className="sr-label">Job link</label>
          <textarea id="addjob-url" rows={3} value={url} disabled={busy} autoFocus
                    placeholder="Paste the job posting's link (https://…)"
                    onChange={(e) => setUrl(e.target.value)} />
          <label htmlFor="addjob-status" className="sr-label">Status</label>
          <select id="addjob-status" className="sel" value={status} disabled={busy}
                  onChange={(e) => setStatus(e.target.value)}>
            <option value="">No status</option>
            {ADD_STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
          </select>
          <p className="muted">
            {status ? "Saved with this status, and written to the Google Sheet too."
              : "Saved like a job a scan found. Pick a status to also write it to the Google Sheet."}
          </p>
          <div className="addjob-row">
            <button className="navbtn" disabled={busy || !url.trim()} onClick={run}>
              {busy ? "Adding…" : "Add"}
            </button>
            <button className="navbtn" disabled={busy} onClick={() => setOpen(false)}>Close</button>
          </div>
          <p className="muted" aria-live="polite">{busy ? step : ""}</p>
          {error && <p className="addjob-err" role="alert">{error}</p>}
          {result && <Done r={result} />}
        </div>
      )}
    </>
  );
}

function Done({ r }: { r: AddJobResult }) {
  const j = r.job;
  const co = r.company;
  const company =
    co.result === "added" ? (co.board !== "other"
      ? `added to your list; scans read its ${co.board} board from now on`
      : "added to your list; Job Radar is looking for a careers page it can scan")
    : co.result === "updated" ? "already in your list; its careers page link was updated"
    : "already in your list";
  const score = j.score ?? r.score?.score;
  return (
    <div className="addjob-done">
      <b>{r.existed ? "Already in Job Radar" : "Added"}:</b> {j.title} at {j.company}
      <ul>
        <li>Company: {company}</li>
        <li>Posted {fmtDate(j.posted_at)} · added {fmtDate(j.first_seen)}</li>
        <li>{score != null ? `Score ${score}/10` : "Not scored yet: the next scan scores it"}</li>
        {r.outside && <li>Outside your filters ({r.outside}): saved anyway</li>}
        {r.status && <li>Status: {statusLabel(r.status)}{r.sheet ? ` · sheet: ${r.sheet}` : ""}</li>}
        <li className="muted">Read from: {r.read_by}. Sync companies and Sync jobs send it to the online copy.</li>
      </ul>
    </div>
  );
}
