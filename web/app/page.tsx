"use client";
import { useCallback, useEffect, useState } from "react";
import { TopBar } from "@/components/TopBar";
import { Controls } from "@/components/jobs/Controls";
import { Grid } from "@/components/jobs/Grid";
import { JobStats } from "@/components/jobs/JobStats";
import { MatchMade } from "@/components/jobs/MatchMade";
import { Panel } from "@/components/jobs/Panel";
import { BatchBar, ScanRow } from "@/components/jobs/ScanBar";
import { loadProfile, loadSkills, loadState, restoreDays, stopPolling } from "@/lib/jobsActions";
import { topJobs, useJobs } from "@/lib/store";

// The jobs page: every tracked job as a tile, tinted by how well it matches the
// resume, with a live scan that lights tiles up as they are scored.
export default function JobsPage() {
  const [matchOpen, setMatchOpen] = useState(false);

  useEffect(() => {
    restoreDays();
    loadProfile();
    loadSkills();
    loadState();
    return stopPolling;
  }, []);

  const onScanDone = useCallback(() => {
    if (topJobs(useJobs.getState().jobs).length) setMatchOpen(true);
  }, []);
  const closeMatch = useCallback(() => setMatchOpen(false), []);

  return (
    <>
      <TopBar><JobStats /></TopBar>
      <Controls />
      <ScanRow onDone={onScanDone} />
      <BatchBar />
      <main>
        <Grid />
        <Panel />
      </main>
      {matchOpen && <MatchMade onClose={closeMatch} />}
    </>
  );
}
