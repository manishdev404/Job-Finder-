// A status set on a job online: only the three that go to the Google Sheet
// (online.ts). On the laptop the Python server answers this URL instead.
import { failed, json } from "@/lib/server/cloud";
import { setOnline } from "@/lib/server/online";

export const dynamic = "force-dynamic";
export const maxDuration = 30;            // Supabase, then the Google Sheet's script

export async function POST(req: Request, { params }: { params: Promise<{ id: string }> }) {
  try {
    const { id } = await params;
    const body = await req.json().catch(() => ({}));
    return json(await setOnline({ jobId: id, status: String(body?.status ?? "") }));
  } catch (e) { return failed(e); }
}
