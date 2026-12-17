"use client";
import { useMemo } from "react";
import { StatusSelect } from "@/components/StatusSelect";
import { saveStatus } from "@/lib/jobsActions";
import { addedLabel, dayLabel, postedLabel, splitSkills } from "@/lib/format";
import { ONLINE_STATUSES, TYPE_LABEL, WORK_LABEL } from "@/lib/labels";
import { jobById, useJobs } from "@/lib/store";

// The clicked tile: what the posting says, and its status.
export function SelectedJob() {
  const job = useJobs((s) => jobById(s.jobs, s.selectedId));
  const statusNote = useJobs((s) => s.statusNote);
  const skills = useJobs((s) => s.skills);
  const cloud = useJobs((s) => s.mode.cloud);      // online copy: three statuses only
  // your resume's skills, lower-cased, to mark a job's skills you have
  const yours = useMemo(() => new Set((skills?.skills || []).map((k) => k.name.toLowerCase())), [skills]);

  if (!job) return <div className="seljob"><div className="muted">click a tile to see the job and set its status</div></div>;

  const meta = [job.company, job.location, job.score !== null && job.score !== undefined
    ? `${job.score}/10` : "not scored yet", postedLabel(job), addedLabel(job)].filter(Boolean).join(" · ");
  // What the posting states as data: work mode, type, pay, dates.
  const facts = [WORK_LABEL[job.work_mode || ""], TYPE_LABEL[job.employment_type || ""], job.salary,
    job.closes_at ? `applications close ${dayLabel(job.closes_at)}` : "",
    // an evergreen posting: re-dated by edits, first put up long ago
    job.first_posted && (job.posted_at || 0) - job.first_posted > 30 * 86400
      ? `first posted ${dayLabel(job.first_posted)}` : ""].filter(Boolean);
  const must = splitSkills(job.skills), nice = splitSkills(job.skills_nice);

  const note = statusNote && statusNote.id === job.id ? statusNote : null;
  const busy = !!note?.busy;

  return (
    <div className="seljob">
      <div className="sj-title">{job.title}</div>
      <div className="sj-meta">{meta}</div>
      <div className="sj-meta">Role: {job.role || "—"} · Experience asked: {job.experience || "not stated"}</div>
      {facts.length > 0 && <div className="sj-meta sj-facts">{facts.join(" · ")}</div>}
      {must.length > 0 && <SkillRow label="Must have" names={must} must yours={yours} />}
      {nice.length > 0 && <SkillRow label="Nice to have" names={nice} must={false} yours={yours} />}
      {job.reason && <div className="sj-reason">{job.reason}</div>}
      <div className="sj-actions">
        <StatusSelect value={job.app_status || "not_applied"} disabled={busy}
                      only={cloud ? ONLINE_STATUSES : undefined}
                      onChange={(status) => saveStatus(job, status)} />
        {job.url && <a className="sj-open" href={job.url} target="_blank" rel="noopener">Open posting ↗</a>}
        <span className="sj-saved">{note ? note.text : ""}</span>
      </div>
    </div>
  );
}

// A posting's skills, marked by whether your resume names them.
function SkillRow({ label, names, must, yours }: {
  label: string; names: string[]; must: boolean; yours: Set<string>;
}) {
  const have = names.filter((n) => yours.has(n.toLowerCase())).length;
  return (
    <div className="sj-skills">
      <div className="sj-meta">{must && yours.size ? `${label} · ${have} of ${names.length} on your resume` : label}</div>
      <div className="skills">
        {names.map((n) => {
          const mine = yours.has(n.toLowerCase());
          return (
            <span key={n} className={"sk " + (mine ? "good" : must ? "missing" : "listed")}
                  title={mine ? "on your resume" : "not on your resume"}>{n}</span>
          );
        })}
      </div>
    </div>
  );
}
