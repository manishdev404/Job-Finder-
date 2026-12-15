"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef } from "react";
import { runSearch } from "@/lib/jobsActions";
import { STATUS_DOTS, STATUS_LABEL } from "@/lib/labels";
import { useJobs } from "@/lib/store";

// Title, status legend and every filter above the grid.
export function Controls() {
  const jobs = useJobs((s) => s.jobs);
  const filters = useJobs((s) => s.filters);
  const profile = useJobs((s) => s.profile);
  const setFilter = useJobs((s) => s.setFilter);

  const companies = useMemo(() => [...new Set(jobs.map((j) => j.company))].sort(), [jobs]);
  // Role names come from the jobs themselves (config.yaml filters.roles plus
  // "Skill match"), ordered by role priority, as in the grid.
  const roles = useMemo(() => {
    const rank: Record<string, number> = {};
    for (const j of jobs) if (j.role) rank[j.role] = Math.min(rank[j.role] ?? 99, j.role_rank || 9);
    return Object.keys(rank).sort((a, b) => rank[a] - rank[b] || a.localeCompare(b));
  }, [jobs]);

  // A choice no job has any more is cleared, so the grid never filters by a ghost.
  useEffect(() => {
    if (!jobs.length) return;
    if (filters.company && !companies.includes(filters.company)) setFilter("company", "");
    if (filters.role && !roles.includes(filters.role)) setFilter("role", "");
  }, [jobs.length, companies, roles, filters.company, filters.role, setFilter]);

  const first = profile?.name ? profile.name.split(" ")[0] : "you";

  return (
    <div className="titlerow">
      <div className="titlehead">
        <h1>Picking the best company for <span>{first}</span></h1>
        <StatusLegend />
      </div>
      <div className="controls">
        <SearchBox />
        <select className="sel" title="Minimum match" value={filters.min}
                onChange={(e) => setFilter("min", Number(e.target.value))}>
          <option value={0}>any match</option>
          {[5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}+</option>)}
        </select>
        <select className="sel" title="Company" value={filters.company}
                onChange={(e) => setFilter("company", e.target.value)}>
          <option value="">all companies</option>
          {companies.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select className="sel" title="Role" value={filters.role}
                onChange={(e) => setFilter("role", e.target.value)}>
          <option value="">all roles</option>
          {roles.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <select className="sel" title="Application status" value={filters.status}
                onChange={(e) => setFilter("status", e.target.value)}>
          <option value="">any status</option>
          <option value="none">not applied yet</option>
          <option value="any">all I&apos;ve acted on</option>
          {Object.entries(STATUS_LABEL).filter(([st]) => st !== "not_applied")
            .map(([st, label]) => <option key={st} value={st}>{label}</option>)}
        </select>
        <label className="chk">
          <input type="checkbox" checked={filters.newOnly}
                 onChange={(e) => setFilter("newOnly", e.target.checked)} /> new this week
        </label>
        <Link className="navbtn" href="/history">Job apply history</Link>
      </div>
    </div>
  );
}

function SearchBox() {
  const ref = useRef<HTMLInputElement>(null);
  const debounce = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(debounce.current), []);
  return (
    <input ref={ref} className="search" type="search" autoComplete="off"
           placeholder="Search role or company — e.g. react, intern, Adobe"
           onChange={(e) => {
             const v = e.target.value;
             clearTimeout(debounce.current);
             debounce.current = setTimeout(() => runSearch(v), 220);
           }}
           onKeyDown={(e) => {
             if (e.key !== "Escape" || !ref.current) return;
             ref.current.value = "";
             clearTimeout(debounce.current);
             runSearch("");
           }} />
  );
}

// What the dot on a job tile means, and how many jobs have it.
function StatusLegend() {
  const jobs = useJobs((s) => s.jobs);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const j of jobs) if (j.app_status) c[j.app_status] = (c[j.app_status] || 0) + 1;
    return c;
  }, [jobs]);
  return (
    <div className="stlegend" title="What the dot on a job tile means, and how many jobs have it">
      {STATUS_DOTS.map(([color, sts]) => {
        const n = sts.reduce((a, st) => a + (counts[st] || 0), 0);
        return (
          <span key={sts.join()} className={n ? "lg" : "lg zero"}>
            <i style={{ background: color }} />
            {sts.map((st) => STATUS_LABEL[st] || st).join(" / ")} <b>{n}</b>
          </span>
        );
      })}
    </div>
  );
}
