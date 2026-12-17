# Job Radar

Crawls the careers pages of about 7,400 companies, keeps the jobs you can take
in India or remotely, scores each one against your resume, and emails you the
new ones every 2 hours.

![Jobs, with one opened](docs/grid.png)

## What it does

- **Crawls 25 hiring platforms**: Workday, Greenhouse, Lever, Oracle, Darwinbox,
  Zoho and more. Fast and slow sites go in separate queues, so slow ones don't
  hold up the rest.
- **Filters before any AI runs**: location, then role, seniority and experience.
- **Scores each job 0–10** against your resume with an LLM. Senior roles are
  capped in code, so they don't crowd out the jobs you can actually get.
- **Emails new openings**, newest first, and never sends the same job twice.
- **Tracks your applications**, with an optional copy in
  [Google Sheets](docs/sheet-sync.gs) and Supabase. "Add to sheet draft" and
  "Add to sheet Sapna" save a job to the sheet to apply to later; Applied
  moves the same row on.
- **Uses an AI agent** (LangGraph + Playwright) only on careers pages the
  crawler can't read.

<p>
  <img src="docs/history.png" alt="Application history" width="64%">
  <img src="docs/email.png" alt="New openings email" width="34%">
</p>

## Quick start

You need Python 3.11+ and Node.js 20.9+.

```bash
git clone https://github.com/manishdev404/Job-Finder-.git && cd Job-Finder-
cp .env.example .env                 # AI key and Gmail App Password
cp config.example.yaml config.yaml   # your email, resume path and filters
./start.sh                           # first run installs everything
```

Then open http://localhost:3000. On Windows, use `start.bat`.

## Crawl on a timer (Linux)

```bash
./timer.sh on       # crawl, score and email every 2 hours, no page needed
./timer.sh status   # next run and the last crawls
./timer.sh off
```

## Commands

```bash
./start.sh scan                # crawl only, in the terminal
./start.sh digest --new-only   # email what's new
./start.sh test                # send a test email
./start.sh sync                # copy everything to Supabase
```

## How it's built

| Part | Stack |
|---|---|
| Crawler, scoring, email | Python |
| API | FastAPI, REST and Server-Sent Events |
| Web app | Next.js, React, TypeScript |
| Data | SQLite locally, Supabase (PostgreSQL) in the cloud |
| Agent | LangGraph, Playwright |

Design notes are in [OVERVIEW.md](OVERVIEW.md).

## Tests

```bash
for t in tests/test_*.py; do .venv-linux/bin/python "$t"; done
```

## Notes

Built by [@suvamneog](https://github.com/suvamneog). The grid UI took small
inspiration from [this post](https://x.com/sarvagya_kul/status/2100980770206879849).

MIT
