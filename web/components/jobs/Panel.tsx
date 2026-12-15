"use client";
import { useMemo } from "react";
import { Logo } from "@/components/Logo";
import { safeParse } from "@/lib/format";
import { CHECKS } from "@/lib/labels";
import { checksJob, topJobs, useJobs } from "@/lib/store";
import { SelectedJob } from "./SelectedJob";

// The column right of the grid.
export function Panel() {
  return (
    <aside className="panel">
      <div className="selcard">
        <div className="kicker">Selected job</div>
        <SelectedJob />
      </div>

      <div className="row">
        <ProfileCard />
        <Looking />
      </div>

      <div className="kicker sec">Your skills <span className="muted">· most done first</span></div>
      <Skills />
      <div className="skillkey muted">
        <i className="sk top" />your 10/10 · <i className="sk good" />your 8/10 · <i className="sk strong" />used at work ·{" "}
        <i className="sk working" />in a project · <i className="sk listed" />only listed
      </div>

      <div className="kicker sec">Build next</div>
      <BuildNext />

      <div className="kicker sec">Experience</div>
      <Experience />

      <div className="kicker sec">Checking</div>
      <Checks />

      <div className="kicker sec">Recent crawls</div>
      <Crawls />

      <div className="kicker sec">High probability of interviewing</div>
      <Tops />
    </aside>
  );
}

export function profileInitials(name?: string) {
  return name ? name.split(" ").map((w) => w[0]).slice(0, 2).join("") : "?";
}

function ProfileCard() {
  const p = useJobs((s) => s.profile);
  return (
    <div className="profile">
      <div className="avatar">{profileInitials(p?.name)}</div>
      <div>
        <div className="kicker">Profile</div>
        <div className="pname">{p?.name || "—"}</div>
        <div className="pmeta">{p?.headline || ""}</div>
        <div className="pmeta">{p?.location || ""}</div>
      </div>
    </div>
  );
}

// What the scan is reading or scoring right now.
function Looking() {
  const lk = useJobs((s) => s.scan.looking);
  return (
    <div className="looking">
      <div className="kicker">Looking at</div>
      <div className="lk-company">{lk ? lk.company : "idle"}</div>
      <div className="lk-title">{lk?.title}</div>
      <div className="lk-score">{lk?.score}</div>
    </div>
  );
}

// Resume skills, most done first (skill.py).
function Skills() {
  const d = useJobs((s) => s.skills);
  if (!d) return <div className="skills"><span className="muted">reading your resume…</span></div>;
  if (!d.skills?.length) {
    return <div className="skills"><span className="muted">{d.error || "no skills found on the resume"}</span></div>;
  }
  return (
    <div className="skills">
      {d.skills.map((k) => (
        <span key={k.name} className={`sk ${k.tier}`}
              title={`${k.category} · work ${k.work} · projects ${k.projects}${k.listed ? " · listed" : ""} · ` +
                     (k.rating ? `your rating ${k.rating}/10` : `score ${k.score}`)}>{k.name}</span>
      ))}
    </div>
  );
}

// Per track, what the collected jobs ask for that the resume only lists or lacks.
function BuildNext() {
  const d = useJobs((s) => s.skills);
  return (
    <div className="workon">
      {(d?.tracks || []).map((t) => (
        <div className="track" key={t.label}>
          <div className="tr-head">{t.label} <span className="muted">· {t.jobs} jobs</span></div>
          <div className="skills">
            {t.work_on.length ? t.work_on.map((a) => (
              <span key={a.name} className={`sk ${a.yours}`}
                    title={`asked by ${Math.round(a.share * 100)}% of these jobs; on your resume: ${a.yours}`}>
                {a.name} <b>{Math.round(a.share * 100)}%</b>
              </span>
            )) : <span className="muted">{t.jobs ? "you cover what these jobs ask" : "no jobs of this kind collected yet"}</span>}
          </div>
        </div>
      ))}
    </div>
  );
}

function Experience() {
  const d = useJobs((s) => s.profile);
  if (!d) return <ul className="exp"><li className="muted">loading…</li></ul>;
  if (!d.experience?.length) return <ul className="exp"><li className="muted">{d.error || "no resume parsed"}</li></ul>;
  return (
    <ul className="exp">
      {d.experience.map((e, i) => (
        <li key={i}>
          <div><div className="org">{e.org}</div><div className="role">{e.role}</div></div>
          <div className="yr">{e.years}</div>
        </li>
      ))}
    </ul>
  );
}

// The model's own per-criterion judgement. A job with no breakdown reads zero
// rather than inventing a number.
function Checks() {
  const scoringOn = useJobs((s) => s.scoringOn);
  const job = useJobs(checksJob);
  if (!scoringOn) {
    return (
      <ul className="checks">
        <li className="offnote">Scoring is off. Openings, closures and the weekly email still work — set{" "}
          <code>llm.provider</code> in config.yaml to rank them.</li>
      </ul>
    );
  }
  const bd = !job?.breakdown ? {} : typeof job.breakdown === "string" ? safeParse(job.breakdown) : job.breakdown;
  return (
    <ul className="checks">
      {CHECKS.map(([key, claim]) => {
        const val = Math.max(0, Math.min(100, Number(bd[key]) || 0));
        return (
          <li key={key}>
            <span className="k">{key}</span>
            <span className="claim">{claim}</span>
            <span className="bar"><i style={{ width: `${val}%` }} /></span>
            <span className="n">{val}</span>
          </li>
        );
      })}
    </ul>
  );
}

// One line per crawl: how many companies it read out of all on file, and why
// the rest were not read (fresh, or no readable board).
function Crawls() {
  const rows = useJobs((s) => s.crawls);
  if (!rows.length) return <ul className="crawls"><li className="muted">no crawl recorded yet</li></ul>;
  return (
    <ul className="crawls">
      {rows.map((c) => {
        const when = new Date(c.started_at * 1000).toLocaleString([], {
          day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
        const detail = [
          `${c.ok} ok`, c.failed ? `${c.failed} failed` : "",
          c.skipped ? `${c.skipped} skipped (read recently)` : "",
          c.in_db - c.readable > 0 ? `${c.in_db - c.readable} no readable board` : "",
          `${c.new_jobs} new jobs`,
        ].filter(Boolean).join(" · ");
        return (
          <li key={c.started_at}>
            <div><b>{c.ok + c.failed}</b> of {c.in_db} companies checked
              {!c.finished_at && <> <span className="cr-live">running</span></>}
              <span className="muted"> · {c.source} · {when}</span></div>
            <div className="muted">{detail}</div>
          </li>
        );
      })}
    </ul>
  );
}

function Tops() {
  const jobs = useJobs((s) => s.jobs);
  const scoringOn = useJobs((s) => s.scoringOn);
  const top = useMemo(() => topJobs(jobs), [jobs]);
  if (!top.length) {
    return <div className="tops"><div className="muted">{scoringOn ? "nothing scored yet" : "ranking needs a model"}</div></div>;
  }
  return (
    <div className="tops">
      {top.map((j) => (
        <a key={j.id} className="top" href={j.url || "#"} target="_blank" rel="noopener"
           title={`${j.title} — ${j.company}` + (j.reason ? `\n${j.reason}` : "")}>
          <div className="toplogo"><Logo domain={j.domain} company={j.company} size={24} /></div>
          <div className="pct">{(j.score ?? 0) * 10}%</div>
          <div className="co">{j.company}</div>
        </a>
      ))}
    </div>
  );
}
