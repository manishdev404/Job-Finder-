# Job Radar web (Next.js)

Job Radar's only UI. (The old Python pages in `jobradar/web/static/`, and the
AI apply queue page with them, are gone.)

| Route      | Page                |
|------------|---------------------|
| `/`        | Jobs grid + scan    |
| `/history` | Job apply history   |

The Python server (FastAPI on port 8765) owns the data, the crawler and the
scoring and serves only `/api/*`. This app forwards every `/api/*` request to
it (see `next.config.ts`).

## Run it

Needs Node.js 20.9 or newer.

```bash
./start.sh                 # in the repo root: installs, builds, and runs both
                           # servers; the page is http://localhost:3000
```

While working on the UI, run the API and the dev server separately:

```bash
.venv-linux/bin/python -m uvicorn jobradar.web.server:app --port 8765   # repo root
cd web && npm run dev      # http://localhost:3000, reloads on save
```

If the Python server runs somewhere else, copy `.env.example` to `.env.local`
and set `JOBRADAR_API`. It is read when the app is built (`npm run build`)
or when `npm run dev` starts.

## Online copy: Supabase + Vercel

The laptop stays the only writer. Every scan copies its jobs to Supabase; the
**Sync companies** / **Sync jobs** buttons next to Scan (and `./start.sh sync`)
send whatever is still waiting. On Vercel this same app reads those tables,
read-only: no Scan, no status changes.

1. **Supabase tables, once:** Supabase -> SQL Editor -> paste
   `supabase/schema.sql` -> Run.
2. **Laptop:** in the repo root `.env` set `SUPABASE_URL` and
   `SUPABASE_SECRET_KEY`, restart `./start.sh`, then `./start.sh sync` for the
   first full copy.
3. **Vercel:** import the repo, set **Root Directory** to `web`, and add these
   Environment Variables:

   | Name                  | Value                                          |
   |-----------------------|------------------------------------------------|
   | `SUPABASE_URL`        | `https://<project>.supabase.co`                |
   | `SUPABASE_SECRET_KEY` | the `sb_secret_...` key (server-side only)     |
   | `JOBRADAR_PIN`        | a PIN (e.g. 4 digits) the online page asks for |

   Vercel sets `VERCEL=1`, which switches the app to Supabase. Anywhere else,
   `JOBRADAR_DATA=supabase` does the same.

`lib/server/` reads Supabase; the route files in `app/api/` answer from it.
Locally `next.config.ts` forwards `/api/*` to the Python server ahead of them.
`proxy.ts` sends every visitor to the PIN screen (`/unlock`) when `JOBRADAR_PIN` is set.

## Layout

```
app/              routes: page.tsx (jobs), history/; globals.css
components/       TopBar, Logo, StatusSelect; jobs/ = the jobs page's parts
lib/api.ts        every call to the backend - the only file that knows about it
lib/store.ts      the jobs page's state (Zustand): server data, filters, live scan
lib/jobsActions.ts loading, search, scan stream, status changes
lib/types.ts      the data shapes
lib/labels.ts     words shown for status codes and checks
```

## Moving to Firebase later

Pages and the store never call `fetch` themselves; they call the functions in
`lib/api.ts`. Moving the data to Firebase means reimplementing those functions
(Firestore reads/writes, and a listener in place of the `/api/scan` stream)
while keeping the types in `lib/types.ts`.
