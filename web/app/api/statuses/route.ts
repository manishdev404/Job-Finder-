import { json } from "@/lib/server/cloud";
import { STATUS_LABEL } from "@/lib/labels";

export function GET() {
  return json({ statuses: Object.keys(STATUS_LABEL) });
}
