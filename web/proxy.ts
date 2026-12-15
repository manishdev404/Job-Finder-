// The online copy holds your job search and application notes: when
// JOBRADAR_PIN is set (Vercel -> Settings -> Environment Variables), every
// page and /api call needs the PIN first, entered on /unlock. Unset (on the
// laptop), nothing is asked.
import { NextResponse, type NextRequest } from "next/server";
import { PIN_COOKIE, pinSet, pinToken } from "./lib/server/pin";

export async function proxy(req: NextRequest) {
  const pin = pinSet();
  if (!pin) return NextResponse.next();
  const { pathname, search } = req.nextUrl;
  if (pathname === "/unlock" || pathname === "/api/unlock") return NextResponse.next();
  if (req.cookies.get(PIN_COOKIE)?.value === (await pinToken(pin))) return NextResponse.next();

  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Locked: enter the PIN" }, { status: 401 });
  }
  const url = req.nextUrl.clone();
  url.pathname = "/unlock";
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url);
}

export const config = {
  // everything except Next's own static files
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
