// Full-text search in Supabase, like server.py /api/search: every word must
// match the title, company, location or description. Only ids come back.
import { failed, json, quoted, selectAll } from "@/lib/server/cloud";

export const dynamic = "force-dynamic";

export async function GET(req: Request) {
  const q = new URL(req.url).searchParams.get("q") || "";
  const words = q.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 6);
  if (!words.length) return json({ ids: null });       // null = no query
  const each = words.map((w) => {
    const v = quoted(`*${w}*`);
    return `or(title.ilike.${v},company.ilike.${v},location.ilike.${v},description.ilike.${v})`;
  });
  try {
    const rows = await selectAll<{ id: string }>("jobs",
      `select=id&closed_at=is.null&and=(${encodeURIComponent(each.join(","))})`);
    return json({ ids: rows.slice(0, 4000).map((r) => r.id) });
  } catch (e) { return failed(e); }
}
