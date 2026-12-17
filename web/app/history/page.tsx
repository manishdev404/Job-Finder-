"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { StatusSelect } from "@/components/StatusSelect";
import { Stat, TopBar } from "@/components/TopBar";
import * as api from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { APPLIED, LEGACY_STATUS_LABEL, ONLINE_STATUSES, STATUS_LABEL, statusLabel } from "@/lib/labels";
import type { Application } from "@/lib/types";

// Every application: set its status, add a note, add one by hand, export.
export default function HistoryPage() {
  const [apps, setApps] = useState<Application[] | null>(null);
  const [filter, setFilter] = useState("");     // status pill; "" = all
  const [q, setQ] = useState("");
  const [readOnly, setReadOnly] = useState(false);   // the online copy: three statuses, no other edits

  const load = useCallback(async () => {
    try {
      const d = await api.getApplications();
      setApps(d.applications);
      setReadOnly(!!d.cloud);
    } catch { setApps((a) => a ?? []); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const list = useMemo(() => apps ?? [], [apps]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const a of list) c[a.status] = (c[a.status] || 0) + 1;
    return c;
  }, [list]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return list.filter((a) => (!filter || a.status === filter) && (!needle ||
      [a.company, a.title, a.skills, a.notes, a.location, a.status]
        .some((v) => (v || "").toLowerCase().includes(needle))));
  }, [list, filter, q]);

  return (
    <>
      <TopBar>
        <Stat label="Tracked">{list.length}</Stat>
        <Stat label="Applied">{list.filter((a) => APPLIED.has(a.status)).length}</Stat>
        <Stat label="In process">{counts.in_process || 0}</Stat>
        <Stat label="Interviews">{(counts.interview || 0) + (counts.offer || 0)}</Stat>
      </TopBar>

      <div className="titlerow">
        <h1>Job apply history</h1>
        <div className="controls">
          <input className="search" type="search" autoComplete="off" value={q}
                 onChange={(e) => setQ(e.target.value)} placeholder="Search company, role, skill, notes" />
          <button className="navbtn" type="button" onClick={() => downloadCsv(list)}>Download CSV</button>
          <Link className="navbtn" href="/">← Back to jobs</Link>
        </div>
      </div>

      <div className="hwrap">
        <div className="hsum">
          <Pill on={filter === ""} label="All" n={list.length} onClick={() => setFilter("")} />
          {Object.entries({ ...STATUS_LABEL, ...LEGACY_STATUS_LABEL }).filter(([v]) => counts[v]).map(([v, label]) => (
            <Pill key={v} on={filter === v} label={label} n={counts[v]}
                  onClick={() => setFilter(filter === v ? "" : v)} />
          ))}
        </div>
        <div className="tablewrap">
          <table className="hist">
            <thead><tr>
              <th>Date</th><th>Company / role</th><th>Exp. asked</th><th>Top skills</th>
              <th>Status</th><th>Match</th><th>Notes</th><th></th>
            </tr></thead>
            <tbody>
              {apps === null ? <tr><td colSpan={8} className="empty">loading…</td></tr>
                : !shown.length ? <tr><td colSpan={8} className="empty">{list.length ? "Nothing matches."
                  : "No history yet. Set a status on a job, or import your tracker: ./run.sh import-applied private/JOB\\ APPLY.xlsx"}</td></tr>
                : shown.map((a) => <Row key={a.id} a={a} reload={load} readOnly={readOnly} />)}
            </tbody>
          </table>
        </div>
        {readOnly
          ? <p className="sr-status">Online copy: a status can be set to Applied, Add to sheet draft or Add to sheet
              Sapna here. Notes, other statuses and new rows are changed in Job Radar on the laptop.</p>
          : <AddForm reload={load} />}
      </div>
    </>
  );
}

function Pill({ on, label, n, onClick }: { on: boolean; label: string; n: number; onClick: () => void }) {
  return <button type="button" className={on ? "on" : ""} onClick={onClick}>{label}<b>{n}</b></button>;
}

function sheetWarning(sheet?: string) {
  if (sheet && sheet.startsWith("Google Sheet not updated")) alert(sheet);
}

function Row({ a, reload, readOnly }: { a: Application; reload: () => Promise<void>; readOnly: boolean }) {
  const [notes, setNotes] = useState(a.notes || "");
  const saved = useRef(a.notes || "");          // what the server has
  useEffect(() => { saved.current = a.notes || ""; setNotes(a.notes || ""); }, [a.notes]);

  const setStatus = async (status: string) => {
    try {
      const done = await api.updateApplication(a.id, { status });
      await reload();
      sheetWarning(done.sheet);
    } catch (e) {
      alert(`Not saved: ${(e as Error).message}`);    // the dropdown stays at the saved status
    }
  };
  const saveNotes = async () => {
    if (notes === saved.current) return;
    try {
      await api.updateApplication(a.id, { status: a.status, notes });
      saved.current = notes;
    } catch (e) {
      alert(`Note not saved: ${(e as Error).message}`);
    }
  };
  const remove = async () => {
    if (!confirm(`Remove ${a.company} — ${a.title || "this application"} from your history?`)) return;
    await api.deleteApplication(a.id);
    await reload();
  };

  return (
    <tr>
      <td className="num" title={a.events && a.events.length > 1
        ? a.events.map((e) => `${fmtDate(e.at)}  ${statusLabel(e.status)}`).join("\n") : undefined}>
        {fmtDate(a.applied_at)}
      </td>
      <td>
        <div className="co">{a.url ? <a href={a.url} target="_blank" rel="noopener">{a.company}</a> : a.company}</div>
        <div className="sub">{[a.title, a.location].filter(Boolean).join(" · ")}</div>
      </td>
      <td className="num">{a.experience || "—"}</td>
      <td className="sub">{a.skills || "—"}</td>
      <td><StatusSelect value={a.status} onChange={setStatus} only={readOnly ? ONLINE_STATUSES : undefined} /></td>
      <td className="num">{a.score !== null && a.score !== undefined ? `${a.score}/10` : "—"}</td>
      <td>
        <input className="notes" value={notes} placeholder={readOnly ? "" : "add a note"} readOnly={readOnly}
               onChange={(e) => setNotes(e.target.value)} onBlur={saveNotes}
               onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
      </td>
      <td>{!readOnly && <button className="del" title="Remove from history" onClick={remove}>✕</button>}</td>
    </tr>
  );
}

function AddForm({ reload }: { reload: () => Promise<void> }) {
  const [key, setKey] = useState(0);    // bumped to reset the form
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      const done = await api.addApplication(Object.fromEntries(f.entries()) as Record<string, string>);
      setKey((k) => k + 1);
      await reload();
      sheetWarning(done.sheet);
    } catch (err) {
      alert(`Not added: ${(err as Error).message}`);
    }
  };
  return (
    <form key={key} className="addrow" autoComplete="off" onSubmit={submit}>
      <input name="company" placeholder="Company *" required />
      <input name="title" placeholder="Role" />
      <input name="url" placeholder="Job link" />
      <StatusSelect name="status" value="applied" />
      <button className="scanbtn" type="submit">Add application</button>
    </form>
  );
}

function downloadCsv(apps: Application[]) {
  const cols = ["applied_at", "company", "title", "location", "status", "experience", "skills", "score", "url", "notes"] as const;
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [cols.join(",")];
  for (const a of apps) {
    lines.push(cols.map((c) => esc(
      c === "applied_at" ? (a.applied_at ? new Date(a.applied_at * 1000).toISOString().slice(0, 10) : "")
      : a[c])).join(","));
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  link.download = "job-apply-history.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}
