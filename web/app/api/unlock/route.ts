// Checks the PIN from /unlock and, when it is right, sets the unlock cookie.
import { PIN_COOKIE, PIN_DAYS, pinSet, pinToken } from "@/lib/server/pin";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const pin = pinSet();
  if (!pin) return Response.json({ ok: true });
  let given = "";
  try { given = String((await req.json())?.pin ?? "").trim(); } catch { /* empty body */ }
  if (given !== pin) {
    // slow down guessing: a 4-digit PIN has only 10,000 possibilities
    await new Promise((r) => setTimeout(r, 1500));
    return Response.json({ ok: false, detail: "Wrong PIN" }, { status: 401 });
  }
  const secure = new URL(req.url).protocol === "https:" ? "; Secure" : "";
  return Response.json({ ok: true }, {
    headers: {
      "Set-Cookie": `${PIN_COOKIE}=${await pinToken(pin)}; Path=/; Max-Age=${PIN_DAYS * 86400}; HttpOnly; SameSite=Lax${secure}`,
      "Cache-Control": "no-store",
    },
  });
}
