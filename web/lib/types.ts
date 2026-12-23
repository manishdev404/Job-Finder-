// The shapes the Python server sends (jobradar/web/server.py). When the data
// moves to Firebase these stay the app's own types; only lib/api.ts changes.

export type Job = {
  id: string;
  title: string;
  company: string;
  domain?: string | null;
  url?: string | null;
  location?: string | null;
  score: number | null;
  reason?: string | null;
  breakdown?: Record<string, number> | string | null;
  app_status?: string | null;
  role?: string | null;
  role_rank?: number | null;
  role_bonus?: number | null;
  experience?: string | null;
  work_mode?: string | null;
  employment_type?: string | null;
  salary?: string | null;
  closes_at?: number | null;
  first_posted?: number | null;
  posted_at?: number | null;
  first_seen?: number | null;
  // saved as "Node.js, React"; a live scan event may carry a list
  skills?: string | string[] | null;
  skills_nice?: string | string[] | null;
};

export type Stats = {
  checked: number;
  total: number;
  would_hire: number;
  avg: number;
  // only /api/state sends the company counts
  crawled?: number;
  in_db?: number;
  listed?: number;
};

export type Crawl = {
  started_at: number;
  finished_at: number | null;
  ok: number;
  failed: number;
  skipped: number;
  in_db: number;
  readable: number;
  new_jobs: number;
  source: string;
};

// Which date a time range looks at: when the job site says the job was
// posted, or when Job Radar found and saved it.
export type DateBy = "posted" | "added";

export type StateResponse = {
  jobs: Job[];
  stats: Stats;
  crawls: Crawl[];
  scoring?: boolean;
  scanning?: boolean;
  scan_days?: number;
  scan_by?: DateBy;
  scan_started?: number;
  sync?: boolean;              // laptop: Supabase is set up, show the Sync buttons
  cloud?: boolean;             // online copy (Vercel): read-only, no Scan
  synced_at?: number | null;   // online: when the laptop last pushed
};

export type SyncStatus = {
  enabled: boolean;
  running?: boolean;
  error?: string;
  at?: number;
  pending?: { companies: number; jobs: number };
  online?: number;        // statuses set on the online copy, waiting to come into jobradar.db
};

// Add job (the top bar's button): one job by its link, read in the background.
export type AddJobResult = {
  job: { id: string; company: string; title: string; posted_at: number | null; first_seen: number;
         score: number | null; location: string | null };
  existed: boolean;
  read_by: string;
  outside: string;                       // the filter rule it breaks, "" when none
  company: { name: string; result: string; board: string; careers_url?: string };
  score?: { score: number; reason: string } | null;
  status?: string;
  sheet?: string;
};
export type AddJobProgress = { step: string; done: boolean; error?: string; result?: AddJobResult };

export type SyncResult = Record<string, { pushed: number; deleted: number } | number>;

export type Profile = {
  name?: string;
  headline?: string;
  location?: string;
  experience?: { org: string; role: string; years: string }[];
  error?: string;
};

export type Skill = {
  name: string;
  tier: string;
  category: string;
  work: number;
  projects: number;
  listed: boolean;
  rating?: number | null;
  score: number;
};

export type Track = {
  label: string;
  jobs: number;
  work_on: { name: string; share: number; yours: string }[];
};

export type SkillsResponse = { skills: Skill[]; tracks: Track[]; error?: string };

// One message of the live scan stream (/api/scan). Fields depend on `type`.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ScanEvent = { type: string; [key: string]: any };

export type Application = {
  id: number;
  job_id?: string | null;
  company: string;
  title?: string;
  url?: string;
  location?: string;
  status: string;
  notes?: string;
  applied_at?: number | null;
  experience?: string | null;
  skills?: string | null;
  score?: number | null;
  events?: { at: number; status: string }[];
};
