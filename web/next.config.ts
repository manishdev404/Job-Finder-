import type { NextConfig } from "next";

// Two places this app runs, one set of /api/* URLs for the pages:
// - On the laptop the Python server (FastAPI, ./start.sh) owns the data and
//   the crawler: every /api/* call is forwarded to it, ahead of the route
//   files in app/api/ (beforeFiles), so those never answer locally.
// - On Vercel (or with JOBRADAR_DATA=supabase) there is no Python server: the
//   route files in app/api/ answer from Supabase, read-only.
// Read at build time, as rewrites are fixed when the app is built.
const API = process.env.JOBRADAR_API ?? "http://127.0.0.1:8765";
const cloud = process.env.JOBRADAR_DATA === "supabase" ||
  (!!process.env.VERCEL && process.env.JOBRADAR_DATA !== "local");

const config: NextConfig = {
  // A compressed response is buffered, which would hold back the live scan
  // (Server-Sent Events on /api/scan) until it ends. Everything is local anyway.
  compress: false,
  async rewrites() {
    if (cloud) return [];
    return {
      beforeFiles: [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
      afterFiles: [],
      fallback: [],
    };
  },
};

export default config;
