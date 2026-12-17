import type { DateBy } from "./types";

// Words the pages show for the server's codes.

// Application statuses, in the order the filters and dropdowns show them: the
// ones picked most first (the two "Add to sheet", Applied, Expired, Over exp),
// then the rest in pipeline order. The two "Add to sheet" and Applied also go
// into the Google Sheet tracker.
export const STATUS_LABEL: Record<string, string> = {
  sheet_draft: "Add to sheet draft", sheet_sapna: "Add to sheet Sapna",
  applied: "Applied", expired: "Expired", over_exp: "Over exp",
  not_applied: "Not applied", in_process: "In process",
  referral_asked: "Asked for referral", referral_got: "Got referral",
  contacted: "Contacted", assessment: "Assessment",
  interview: "Interview", offer: "Offer", rejected: "Rejected",
  withdrawn: "Withdrawn",
};

// Statuses the old AI apply engine left on some jobs. They are no longer
// offered, but a job that has one still shows it.
export const LEGACY_STATUS_LABEL: Record<string, string> = {
  queued: "In apply queue (old)", applying: "AI applying (old)", needs_you: "AI needs you (old)",
  failed: "AI apply failed (old)", ai_applied: "AI applied (old)",
};

export const statusLabel = (st: string) => STATUS_LABEL[st] || LEGACY_STATUS_LABEL[st] || st;

// The statuses the online copy (Vercel) can set: the three that go to the
// Google Sheet. The laptop takes them into jobradar.db at its next sync.
export const ONLINE_STATUSES = ["sheet_draft", "sheet_sapna", "applied"];

// Counted as "applied": anything past the decision to apply.
// (ai_applied: an old AI apply - it was sent, so it counts too)
export const APPLIED = new Set(["referral_got", "applied", "ai_applied", "contacted", "assessment",
  "interview", "offer", "rejected", "expired", "withdrawn"]);

export const WORK_LABEL: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };
export const TYPE_LABEL: Record<string, string> = {
  "full-time": "Full-time", "part-time": "Part-time", contract: "Contract",
  temporary: "Temporary", internship: "Internship",
};

// Dot colours on the tiles, grouped the way globals.css colours them.
export const STATUS_DOTS: [string, string[]][] = [
  ["var(--st-draft)", ["sheet_draft"]],
  ["var(--st-sapna)", ["sheet_sapna"]],
  ["var(--st-app)", ["contacted"]],
  ["var(--st-proc)", ["in_process"]],
  ["var(--st-ref-ask)", ["referral_asked"]],
  ["var(--st-ref-got)", ["referral_got"]],
  ["var(--st-good)", ["applied", "assessment", "interview", "offer"]],
  ["var(--st-bad)", ["rejected", "expired", "withdrawn", "over_exp"]],
];

// Score breakdown key -> the plain-language claim its bar measures.
export const CHECKS: [string, string][] = [
  ["skills", "you know the stack"],
  ["seniority", "level fits you"],
  ["location", "you can work there"],
  ["domain", "field you've worked in"],
  ["recency", "experience is current"],
  ["reach", "realistic to land"],
];

// Which date the "Jobs ... in" range looks at; one at a time.
export const DATE_BY: [DateBy, string, string][] = [
  ["posted", "posted", "When the job site says the job was posted. A job the site gives no date for " +
    "counts as posted the day Job Radar found it."],
  ["added", "added", "When Job Radar found the job and saved it."],
];

// "Jobs posted in" choices, in days (0 = any time).
export const POSTED_RANGES: [number, string][] = [
  [0, "any time"], [1, "the last 24 hours"], [2, "the last 48 hours"], [3, "the last 3 days"],
  [7, "the last 7 days"], [15, "the last 15 days"], [30, "the last 30 days"],
];
