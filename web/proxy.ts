// The online copy holds your job search and application notes: when
// JOBRADAR_PASSWORD is set (Vercel -> Settings -> Environment Variables), every
// page and /api call asks for it first. The browser shows its own sign-in box;
// any user name works. Unset (on the laptop), nothing is asked.
import { NextResponse, type NextRequest } from "next/server";

export function proxy(req: NextRequest) {
  const password = process.env.JOBRADAR_PASSWORD;
  if (!password) return NextResponse.next();
  const auth = req.headers.get("authorization") || "";
  if (auth.startsWith("Basic ")) {
    const given = atob(auth.slice(6)).split(":").slice(1).join(":");
    if (given === password) return NextResponse.next();
  }
  return new NextResponse("Job Radar: password needed", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Job Radar", charset="UTF-8"' },
  });
}

export const config = {
  // everything except Next's own static files
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
