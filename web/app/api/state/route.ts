// Online only: locally next.config.ts sends /api/* to the Python server first.
import { failed, json } from "@/lib/server/cloud";
import { cloudState } from "@/lib/server/state";

export const dynamic = "force-dynamic";

export async function GET() {
  try { return json(await cloudState()); } catch (e) { return failed(e); }
}
