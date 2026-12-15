// Scanning runs on the laptop. The stream says so once and ends, so the
// page shows why instead of retrying.
import { READ_ONLY } from "@/lib/server/cloud";

export const dynamic = "force-dynamic";

export function GET() {
  const msg = { type: "error", message: `Scan runs on the laptop. ${READ_ONLY}` };
  return new Response(`data: ${JSON.stringify(msg)}\n\n`, {
    headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store" },
  });
}
