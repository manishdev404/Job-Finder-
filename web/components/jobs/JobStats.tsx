"use client";
import { useEffect, useState } from "react";
import { Stat } from "@/components/TopBar";
import { useJobs } from "@/lib/store";

export function JobStats() {
  const stats = useJobs((s) => s.stats);
  const st = stats || { checked: 0, total: 0, would_hire: 0, avg: 0 };
  // the company counts come only with /api/state; score updates keep the last ones
  const [companies, setCompanies] = useState({ crawled: 0, in_db: 0, listed: 0 });
  useEffect(() => {
    if (stats && stats.crawled !== undefined) {
      setCompanies({ crawled: stats.crawled, in_db: stats.in_db ?? 0, listed: stats.listed ?? 0 });
    }
  }, [stats]);

  return (
    <>
      <Stat label="Companies"
            title={companies.in_db
              ? `${companies.crawled} companies scanned out of ${companies.in_db} in the DB. ${companies.listed} ` +
                "have a job board Job Radar can read; the rest are kept with their careers page only."
              : "Companies scanned, out of every company in the DB"}>
        {companies.crawled}<span className="of">/{companies.in_db}</span>
      </Stat>
      <Stat label="Jobs checked" title="Jobs scored, out of open jobs that passed the filters">
        {st.checked}<span className="of">/{st.total}</span>
      </Stat>
      <Stat label="Would apply">{st.would_hire}</Stat>
      <Stat label="Avg. match">{Number(st.avg).toFixed(2)}</Stat>
      <Stat label="Time"><ScanTimer /></Stat>
      <Stat label="Cost">$0.00</Stat>
    </>
  );
}

// Seconds since this tab's scan started; once done, how long it took.
function ScanTimer() {
  const watching = useJobs((s) => s.scan.watching);
  const startedAt = useJobs((s) => s.scan.startedAt);
  const elapsed = useJobs((s) => s.scan.elapsed);
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!watching) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(t);
  }, [watching]);
  const secs = watching ? Math.max(0, (now - startedAt) / 1000) : elapsed ?? 0;
  return <>{secs.toFixed(1)}</>;
}
