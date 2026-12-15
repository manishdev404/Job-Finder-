"use client";
import { memo, useCallback, useEffect, useMemo, useRef } from "react";
import { Logo } from "@/components/Logo";
import { bucket } from "@/lib/format";
import { statusLabel, WORK_LABEL } from "@/lib/labels";
import { isFiltered, useJobs, visibleJobs } from "@/lib/store";
import type { Job } from "@/lib/types";

// Every job as a tile, tinted by match strength.
export function Grid() {
  const jobs = useJobs((s) => s.jobs);
  const filters = useJobs((s) => s.filters);
  const searchIds = useJobs((s) => s.searchIds);
  const selectedId = useJobs((s) => s.selectedId);
  const highlight = useJobs((s) => s.scan.highlight);

  const shown = useMemo(() => visibleJobs(jobs, filters, searchIds), [jobs, filters, searchIds]);

  // Fetching is the long half of a scan: light up the company being read (or
  // the job being scored) so the grid shows progress instead of sitting still.
  const lit = useMemo(() => {
    const ids: string[] = [];
    if (highlight?.id) ids.push(highlight.id);
    else if (highlight?.company) {
      for (const j of shown) {
        if (j.company !== highlight.company) continue;
        ids.push(j.id);
        if (ids.length >= 40) break;
      }
    }
    return new Set(ids);
  }, [highlight, shown]);

  const tiles = useRef(new Map<string, HTMLDivElement>());
  const register = useCallback((id: string, el: HTMLDivElement | null) => {
    if (el) tiles.current.set(id, el); else tiles.current.delete(id);
  }, []);
  useEffect(() => {
    const first = lit.values().next().value;
    if (first) tiles.current.get(first)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    // scroll only when the highlight moves, not on every reload of the jobs
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [highlight]);

  return (
    <section className="gridwrap">
      <div className="grid" aria-label="Jobs, tinted by match strength">
        {shown.map((j) => (
          <Tile key={j.id} job={j} selected={j.id === selectedId} active={lit.has(j.id)} register={register} />
        ))}
      </div>
      <div className="legend">
        <span>less likely</span><i className="ramp" /><span>more likely</span>
        <span className="sep" />
        <GridNote shown={shown.length} />
      </div>
    </section>
  );
}

const Tile = memo(function Tile({ job, selected, active, register }: {
  job: Job; selected: boolean; active: boolean; register: (id: string, el: HTMLDivElement | null) => void;
}) {
  const title = `${job.title} — ${job.company}` + (job.score !== null ? ` · ${job.score}/10` : "") +
    (job.app_status ? ` · ${statusLabel(job.app_status)}` : "") +
    (job.role ? ` · ${job.role}` : "") + (job.experience ? ` · exp: ${job.experience}` : "") +
    (job.work_mode ? ` · ${WORK_LABEL[job.work_mode] || job.work_mode}` : "");
  const cls = ["tile", bucket(job.score), selected ? "sel" : "", active ? "active" : ""].filter(Boolean).join(" ");
  return (
    <div ref={(el) => register(job.id, el)} className={cls} title={title}
         data-st={job.app_status && job.app_status !== "not_applied" ? job.app_status : undefined}
         onClick={() => useJobs.getState().select(job.id)}
         onDoubleClick={() => { if (job.url) window.open(job.url, "_blank", "noopener"); }}>
      <Logo domain={job.domain} company={job.company} />
    </div>
  );
});

function GridNote({ shown }: { shown: number }) {
  const sc = useJobs((s) => s.scan);
  const total = useJobs((s) => s.jobs.length);
  const filters = useJobs((s) => s.filters);
  let text: string;
  if (sc.watching && (sc.alert || sc.note)) {
    text = sc.alert || sc.note;
  } else if (!total) {
    text = "no jobs yet — press Scan";
  } else if (!shown) {
    text = "nothing matches — clear the filters";
  } else {
    text = (isFiltered(filters) ? `${shown} of ${total} jobs` : `${total} jobs`) +
      " · click a tile to select it, double-click to open the posting";
    if (sc.alert) text = `${sc.alert} · ${text}`;      // the last scan's warning stays in view
  }
  return <span>{text}</span>;
}
