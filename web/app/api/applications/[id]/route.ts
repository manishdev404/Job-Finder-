// A History row's status set online: only the three that go to the Google
// Sheet (online.ts). Notes and removing a row stay on the laptop.
import { failed, json, Refused, refuse } from "@/lib/server/cloud";
import { setOnline } from "@/lib/server/online";

export const dynamic = "force-dynamic";
export const maxDuration = 30;            // Supabase, then the Google Sheet's script

export async function PATCH(req: Request, { params }: { params: Promise<{ id: string }> }) {
  try {
    const id = Number((await params).id);
    const body = await req.json().catch(() => ({}));
    if (!Number.isInteger(id)) throw new Refused("no such application", 404);
    if (body?.notes !== undefined && body?.notes !== null) return refuse();
    return json(await setOnline({ appId: id, status: String(body?.status ?? "") }));
  } catch (e) { return failed(e); }
}

export function DELETE() { return refuse(); }
