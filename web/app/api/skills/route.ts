// Resume skills ranked, as the laptop last pushed them.
import { failed, json, meta } from "@/lib/server/cloud";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return json((await meta("skills")) ?? { skills: [], tracks: [], error: "not synced from the laptop yet" });
  } catch (e) { return failed(e); }
}
