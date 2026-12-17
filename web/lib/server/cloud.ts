// Server-only: the online (Vercel) data source. Reads the Supabase tables the
// laptop pushes to (supabase/schema.sql, jobradar/cloud.py) and answers the
// same /api/* calls the Python server answers locally, in the same shapes.
//
// The service key never leaves the server: route handlers in app/api/ call
// this, the browser only calls /api/*. The laptop writes every table here; the
// one write made online is a status change (online.ts), into status_changes,
// which the laptop takes into jobradar.db at its next sync. The rest is refused.
// Vercel sets VERCEL=1; JOBRADAR_DATA=supabase forces it anywhere else.
export const isCloud = () =>
  process.env.JOBRADAR_DATA === "supabase" ||
  (!!process.env.VERCEL && process.env.JOBRADAR_DATA !== "local");

// A setting as typed in Vercel, without stray quotes or spaces around it.
const env = (name: string) => (process.env[name] || "").trim().replace(/^["']|["']$/g, "").trim();

function settings() {
  const url = (env("SUPABASE_URL") || env("NEXT_PUBLIC_SUPABASE_URL")).replace(/\/+$/, "");
  const key = env("SUPABASE_SECRET_KEY") || env("SUPABASE_SERVICE_ROLE_KEY") ||
    env("SUPABASE_SERVICE_KEY");
  if (!url || !key) {
    // Names only, never values: which Supabase settings this deployment does see.
    const seen = Object.keys(process.env).filter((k) => /SUPABASE|JOBRADAR/i.test(k)).sort();
    const missing = [!url && "SUPABASE_URL", !key && "SUPABASE_SECRET_KEY"].filter(Boolean).join(" and ");
    throw new Error(`${missing} not set in this deployment (settings it sees: ${seen.join(", ") || "none"})`);
  }
  return { url, key };
}

function headers(extra?: Record<string, string>): Record<string, string> {
  const { key } = settings();
  const h: Record<string, string> = { apikey: key, ...extra };
  // An older service_role key is a JWT and goes as the bearer too; a newer
  // sb_secret_ key goes in apikey only.
  if (!key.startsWith("sb_")) h.Authorization = `Bearer ${key}`;
  return h;
}

async function get(path: string, extra?: Record<string, string>): Promise<Response> {
  const { url } = settings();
  const r = await fetch(`${url}/rest/v1/${path}`, { headers: headers(extra), cache: "no-store" });
  if (!r.ok) {
    const text = await r.text();
    const hint = r.status === 404 || text.includes("does not exist")
      ? " - run supabase/schema.sql in the Supabase SQL Editor" : "";
    throw new Error(`Supabase ${path.split("?")[0]}: ${r.status} ${text.slice(0, 200)}${hint}`);
  }
  return r;
}

// Every row of a query. Supabase returns at most 1000 rows a request, so read
// page by page.
export async function selectAll<T>(table: string, query: string, page = 1000): Promise<T[]> {
  const out: T[] = [];
  for (let offset = 0; ; offset += page) {
    const r = await get(`${table}?${query}&limit=${page}&offset=${offset}`);
    const rows = (await r.json()) as T[];
    out.push(...rows);
    if (rows.length < page) return out;
  }
}

// Add one row (the online copy writes only status_changes).
export async function insert(table: string, row: Record<string, unknown>): Promise<void> {
  const { url } = settings();
  const r = await fetch(`${url}/rest/v1/${table}`, {
    method: "POST",
    headers: headers({ "Content-Type": "application/json", Prefer: "return=minimal" }),
    body: JSON.stringify(row),
    cache: "no-store",
  });
  if (!r.ok) {
    const text = await r.text();
    const hint = r.status === 404 || text.includes("does not exist")
      ? " - run supabase/schema.sql in the Supabase SQL Editor" : "";
    throw new Error(`Supabase ${table}: ${r.status} ${text.slice(0, 200)}${hint}`);
  }
}

export async function count(table: string, query = ""): Promise<number> {
  const r = await get(`${table}?select=id${query ? `&${query}` : ""}&limit=1`,
    { Prefer: "count=exact" });
  const range = r.headers.get("content-range") || "";     // "0-0/1234"
  return Number(range.split("/")[1]) || 0;
}

// A `meta` row the laptop pushed (state | profile | skills), null when none yet.
export async function meta<T>(key: string): Promise<T | null> {
  const rows = await selectAll<{ value: T }>("meta", `select=value&key=eq.${encodeURIComponent(key)}`);
  return rows[0]?.value ?? null;
}

// A PostgREST filter value in double quotes, so commas, dots and brackets in
// what you typed stay literal - inside in.(...), or=(...) and and=(...) only.
// A plain eq. takes the quotes as part of the value and matches nothing.
export const quoted = (v: string) => `"${v.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;

export const READ_ONLY =
  "This is the online copy: only Applied, Add to sheet draft and Add to sheet Sapna can be set " +
  "here. Other changes are made in Job Radar on the laptop, then synced here.";

// A refusal with its HTTP status (403, 404...), for failed() to answer with.
export class Refused extends Error {
  constructor(message: string, readonly status = 403) { super(message); }
}

export function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

export function refuse(): Response {
  return json({ detail: READ_ONLY }, 403);
}

export function failed(e: unknown): Response {
  return json({ detail: (e as Error).message || "Supabase error" }, e instanceof Refused ? e.status : 502);
}
