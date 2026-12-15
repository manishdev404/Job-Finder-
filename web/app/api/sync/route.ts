// Sync is the laptop pushing here; online there is nothing to push.
import { json } from "@/lib/server/cloud";

export function GET() {
  return json({ enabled: false, cloud: true });
}
