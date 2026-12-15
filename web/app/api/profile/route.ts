// The resume's name and experience, as the laptop last pushed them.
import { failed, json, meta } from "@/lib/server/cloud";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return json((await meta("profile")) ??
      { name: "", headline: "", location: "", experience: [], error: "not synced from the laptop yet" });
  } catch (e) { return failed(e); }
}
