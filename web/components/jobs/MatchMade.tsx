"use client";
import { useEffect, useState } from "react";
import { Logo } from "@/components/Logo";
import { topJobs, useJobs } from "@/lib/store";
import { profileInitials } from "./Panel";

// The finale after a scan: the grid recedes, the five best step forward.
export function MatchMade({ onClose }: { onClose: () => void }) {
  const jobs = useJobs((s) => s.jobs);
  const profile = useJobs((s) => s.profile);
  const [show, setShow] = useState(false);

  useEffect(() => {
    const raf = requestAnimationFrame(() => setShow(true));
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => { cancelAnimationFrame(raf); document.removeEventListener("keydown", esc); };
  }, [onClose]);

  const top = topJobs(jobs);
  if (!top.length) return null;

  return (
    <div className={show ? "overlay show" : "overlay"} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="mm">
        <div className="mm-profile">
          <div className="mm-av">{profileInitials(profile?.name)}</div>
          <div>
            <div className="kicker">Profile</div>
            <div className="pname">{profile?.name || "—"}</div>
            <div className="pmeta">{profile?.headline || ""}</div>
          </div>
        </div>
        <div className="kicker mm-kicker">Match made</div>
        <h2 className="mm-head">High probability of interviewing you</h2>
        <div className="mm-cards">
          {top.map((j) => (
            <a key={j.id} className="mm-card" href={j.url || "#"} target="_blank" rel="noopener"
               title={`${j.title} — ${j.reason || ""}`}>
              <div className="mm-tile"><Logo domain={j.domain} company={j.company} size={56} /></div>
              <div className="mm-pct">{(j.score ?? 0) * 10}%</div>
              <div className="mm-co">{j.company}</div>
            </a>
          ))}
        </div>
        <button className="mm-close" onClick={onClose}>Back to the grid</button>
      </div>
    </div>
  );
}
