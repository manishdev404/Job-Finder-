"""The JSON API behind the Job Radar web app.

The pages themselves are the Next.js app in web/, which forwards every /api/*
request here. This server owns the data, the crawler and the scoring, and
streams a live scan over Server-Sent Events so tiles light up as they are scored.
"""
from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .. import addjob, cloud, sheet, sources
from ..budget import Budget
from ..cursor import CursorError
from ..llm import RateLimited
from ..main import (ROOT, boards_due, cmd_digest, details_report, fetch_boards, get_profile,
                    get_scorer, load_config, select_jobs, start_crawl)
from ..resume import build_details, extract_text, parse_details
from ..relevance import apply_cap as apply_relevance_cap
from ..seniority import apply_cap
from ..store import STATUSES, Store

@asynccontextmanager
async def lifespan(_app):
    # Only the running server starts the scan-and-email timer; tests that
    # import this module never do.
    threading.Thread(target=_auto_loop, daemon=True, name="auto-email").start()
    yield


app = FastAPI(title="Job Radar", lifespan=lifespan)

_state = {"scanning": False, "started": 0.0}
_lock = threading.Lock()

# The running scan, for a page that joins it late (a reload, another tab, the
# timer's scan): the last event of each kind in the order they last came, and
# the counts no single event holds. A page that joins gets these first, then
# every event as it is sent (_followers), so it shows what the tab that pressed
# Scan shows: the batch, the companies in it, what is being read and scored.
_progress: dict = {}
_followers: list[queue.Queue] = []
_REPLAY = ("batch", "fetch", "fetched", "scoring", "looking", "scored", "lanes", "details",
           "throttled", "error")


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"


def _track(kind: str, data: dict) -> None:
    """Fold one scan event into _progress. Called with _lock held."""
    p = _progress
    if kind in _REPLAY:
        p["last"].pop(kind, None)        # set again: dict order is the order they came
        p["last"][kind] = {"type": kind, **data}
    if kind == "batch":
        p["read"] = 0
    elif kind == "fetch" and data.get("company") != "discovery":
        p["read"] += 1                   # companies read in this batch
    elif kind == "fetched":
        p["new_jobs"] += data.get("new", 0)


def cfg():
    return load_config(ROOT / "config.yaml")


def store():
    return Store(ROOT / "jobradar.db")


def push_soon(*groups: str, meta: bool = True) -> None:
    """Copy changes to Supabase in the background, when it is set up (cloud.py).
    meta=False: the rows only, no page facts (a scan's milestones)."""
    cloud.sync_soon(ROOT, cfg, store, *(groups or ("jobs",)), meta=meta)


# --- application history ------------------------------------------------------

class StatusIn(BaseModel):
    status: str
    notes: str | None = None


class ApplicationIn(BaseModel):
    company: str
    title: str = ""
    url: str = ""
    status: str = "applied"
    notes: str = ""
    location: str = ""


@app.get("/api/statuses")
def statuses():
    return {"statuses": list(STATUSES)}


def _to_sheet(s: Store, app_id: int, was: str | None) -> str:
    """A move to "applied", "sheet_draft" or "sheet_sapna" also goes into the
    Google Sheet tracker (sheet.py): a new row, or the job's row there moved
    to that status. Returns what happened there, "" when nothing was sent."""
    row = s.db.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    if (row is None or row["status"] not in sheet.STATUS_TEXT or row["status"] == was
            or not sheet.enabled()):
        return ""
    job = s.db.execute("SELECT * FROM jobs WHERE id = ?", (row["job_id"],)).fetchone()
    skills = cfg().get("skills") or {}
    mine = list(skills.get("top") or []) + list(skills.get("good") or [])
    return sheet.record(sheet.entry(dict(row), dict(job) if job else None, mine))


@app.post("/api/jobs/{job_id}/status")
def job_status(job_id: str, body: StatusIn):
    s = store()
    before = s.application_for(job_id)
    try:
        app_id = s.set_job_status(job_id, body.status, body.notes)
    except KeyError:
        raise HTTPException(404, "no such job")
    except ValueError as e:
        raise HTTPException(400, str(e))
    push_soon()
    return {"id": app_id, "status": body.status,
            "sheet": _to_sheet(s, app_id, before["status"] if before else None)}


# --- Add job: one job by its link (addjob.py) ------------------------------------
# It reads pages, maybe in the browser, so it can take longer than the page's
# proxy waits for one answer: it runs in the background, and the page asks
# for its progress every second.

class AddJobIn(BaseModel):
    url: str
    status: str = ""          # "", or one of the three that also go to the Google Sheet


_adds: dict[str, dict] = {}


@app.post("/api/jobs/add")
def add_job(body: AddJobIn):
    if not addjob.link_in(body.url):
        raise HTTPException(400, "Paste the job's link: it starts with https://")
    if body.status and body.status not in sheet.STATUS_TEXT:
        raise HTTPException(400, "The status can only be Add to sheet Sapna, Add to sheet draft or Applied.")
    now = time.time()
    for k in [k for k, v in _adds.items() if now - v["at"] > 3600]:
        _adds.pop(k, None)
    task = uuid.uuid4().hex[:12]
    _adds[task] = {"at": now, "step": "Starting…", "done": False}
    threading.Thread(target=_run_add, args=(task, body.url, body.status), daemon=True,
                     name="add-job").start()
    return {"task": task}


@app.get("/api/jobs/add/{task}")
def add_job_progress(task: str):
    t = _adds.get(task)
    if t is None:
        raise HTTPException(404, "no such task")
    return {k: v for k, v in t.items() if k != "at"}


def _score_one(c: dict, s: Store, job_id: str) -> dict | None:
    """Score one job now, as a scan would. None when scoring is off or fails:
    it stays unscored and the next scan scores it."""
    llm = c.get("llm", {})
    if llm.get("provider", "none") in ("none", "", None):
        return None
    row = s.db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    try:
        scorer = get_scorer(c)
        score, reason, breakdown = scorer.score(get_profile(c, scorer), dict(row))
        score, reason = apply_cap(score, row["title"], reason)
        score, reason = apply_relevance_cap(score, breakdown, reason)
        s.save_score(job_id, score, reason, breakdown)
        Budget(s.db, int(llm.get("daily_token_limit", 500_000))).record(getattr(scorer, "tokens_used", 0))
        return {"score": score, "reason": reason}
    except Exception:  # noqa: BLE001 - rate limit, no key: the next scan scores it
        return None


def _run_add(task: str, url: str, status: str) -> None:
    t = _adds[task]
    try:
        c, s = cfg(), store()
        got = addjob.add(url, c, s, step=lambda text: t.update(step=text))
        job_id = got["job"]["id"]
        if got["job"].get("score") is None:
            t["step"] = "Scoring it against your resume…"
            got["score"] = _score_one(c, s, job_id)
        if status:
            t["step"] = "Setting its status…"
            before = s.application_for(job_id)
            app_id = s.set_job_status(job_id, status)
            got["status"] = status
            try:
                got["sheet"] = _to_sheet(s, app_id, before["status"] if before else None)
            except Exception as e:  # noqa: BLE001 - saved here; the sheet is told why
                got["sheet"] = f"not written to the sheet: {type(e).__name__}: {e}"[:200]
        job = dict(s.db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
        job.pop("description", None)
        got["job"] = job
        t.update(done=True, result=got)
        # A company added with a careers site Job Radar does not read: look for a reader.
        if got["company"]["result"] == "added" and got["company"]["board"] == "other":
            addjob.find_reader(s, got["company"]["name"])
    except addjob.AddError as e:
        t.update(done=True, error=str(e))
    except Exception as e:  # noqa: BLE001 - the page shows what went wrong
        t.update(done=True, error=f"{type(e).__name__}: {e}"[:300])


@app.get("/api/applications")
def applications():
    s = store()
    out = []
    for r in s.applications():
        row = dict(r)
        row["events"] = [dict(e) for e in s.events(r["id"])]
        out.append(row)
    return {"applications": out, "statuses": list(STATUSES)}


@app.post("/api/applications")
def add_application(body: ApplicationIn):
    if not body.company.strip():
        raise HTTPException(400, "company is required")
    s = store()
    try:
        app_id = s.add_application(body.company, body.title, body.url, body.status,
                                   notes=body.notes, location=body.location)
    except ValueError as e:
        raise HTTPException(400, str(e))
    push_soon()
    return {"id": app_id, "sheet": _to_sheet(s, app_id, None)}


@app.patch("/api/applications/{app_id}")
def update_application(app_id: int, body: StatusIn):
    s = store()
    before = s.db.execute("SELECT status FROM applications WHERE id = ?", (app_id,)).fetchone()
    try:
        s.update_application(app_id, body.status, body.notes)
    except KeyError:
        raise HTTPException(404, "no such application")
    except ValueError as e:
        raise HTTPException(400, str(e))
    push_soon()
    return {"id": app_id, "status": body.status,
            "sheet": _to_sheet(s, app_id, before["status"] if before else None)}


@app.delete("/api/applications/{app_id}")
def delete_application(app_id: int):
    store().delete_application(app_id)
    push_soon()
    return {"deleted": app_id}


# --- Supabase copy (cloud.py) -------------------------------------------------------

@app.get("/api/sync")
def sync_status():
    """Whether Supabase is set up, the last sync, how many rows wait to go,
    and how many statuses set online wait to come in (the Sync statuses button)."""
    out = cloud.status()
    if out["enabled"]:
        s = store()
        out["pending"] = {g: sum(len(r) + len(d) for r, d, _ in
                                 (cloud.pending(s, t) for t in cloud.GROUPS[g]))
                          for g in cloud.GROUPS}
        try:
            out["online"] = len(cloud.online_changes())
        except cloud.CloudError:
            pass                         # Supabase unreachable: the button shows no count
    return out


@app.post("/api/sync/{group}")
def sync_now(group: str, full: bool = False):
    """The page's Sync buttons: push everything pending in `group`
    (companies | jobs | all) now and say what went."""
    groups = tuple(cloud.GROUPS) if group == "all" else (group,)
    if any(g not in cloud.GROUPS for g in groups):
        raise HTTPException(404, "nothing to sync by that name")
    if not cloud.enabled():
        raise HTTPException(400, "Supabase is not set up: add SUPABASE_URL and "
                                 "SUPABASE_SECRET_KEY to .env, then restart")
    try:
        return {"synced": cloud.sync(ROOT, cfg(), store(), groups, full=full)}
    except cloud.CloudError as e:
        raise HTTPException(502, str(e))


# --- AI apply engine ------------------------------------------------------------

_engine = None


def engine():
    """One engine per server: it owns the browser window."""
    global _engine
    if _engine is None:
        import os
        from ..apply.engine import Engine
        # JOBRADAR_APPLY_DRY_RUN=1: fill every page but stop before Submit.
        _engine = Engine(ROOT, llm_factory=lambda: get_scorer(cfg()),
                         dry_run=bool(os.environ.get("JOBRADAR_APPLY_DRY_RUN")))
    return _engine


class QueueIn(BaseModel):
    job_ids: list[str]


class ResumeIn(BaseModel):
    answer: str | None = None


def _apply_settings() -> dict:
    from ..apply.answers import Profile
    try:
        return Profile(ROOT).engine
    except FileNotFoundError:
        return {}


@app.post("/api/apply/queue")
def apply_enqueue(body: QueueIn):
    """Add jobs to the apply queue. A job below min_match_score_to_apply, at a
    company in skip_companies, or already applied to is refused with why."""
    s, rules = store(), _apply_settings()
    s.expire_old(float(cfg().get("expire_after_days", 45) or 0))   # old ones are refused as expired
    floor = rules.get("min_match_score_to_apply")
    skip = {c.lower() for c in rules.get("skip_companies") or []}
    added, refused = [], []
    for jid in body.job_ids:
        job = s.db.execute("SELECT company, title, score FROM jobs WHERE id = ?", (jid,)).fetchone()
        if job is None:
            refused.append({"id": jid, "why": "no such job"})
            continue
        if job["company"].lower() in skip:
            refused.append({"id": jid, "why": f"{job['company']} is in skip_companies"})
            continue
        if floor is not None and job["score"] is not None and job["score"] < float(floor):
            refused.append({"id": jid, "why": f"match {job['score']}/10 is below {floor}"})
            continue
        try:
            s.enqueue(jid)
            added.append(jid)
        except ValueError as e:
            refused.append({"id": jid, "why": str(e)})
    return {"added": added, "refused": refused}


@app.delete("/api/apply/queue/{app_id}")
def apply_dequeue(app_id: int):
    s = store()
    row = s.db.execute("SELECT status FROM applications WHERE id = ?", (app_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "not in the queue")
    if row["status"] in ("applying", "needs_you"):
        raise HTTPException(409, "being applied to now - use Skip")
    s.update_application(app_id, "not_applied", notes="removed from the apply queue")
    return {"removed": app_id}


@app.get("/api/apply/state")
def apply_state():
    s = store()
    queue = [dict(r) for r in s.apply_queue()]
    for q in queue:
        q.pop("notes", None)
    return {"engine": engine().snapshot(), "queue": queue,
            "done": [dict(r) for r in s.engine_done(20)],
            "settings": _apply_settings()}


@app.get("/api/apply/screen.jpg")
def apply_screen():
    from fastapi.responses import Response
    img = engine().screen()
    if not img:
        raise HTTPException(404, "no picture yet")
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/apply/start")
def apply_start():
    return {"started": engine().start()}


@app.post("/api/apply/arrange")
def apply_arrange():
    """Put the engine's Chrome window on the left half of the screen."""
    return {"placed": engine().place_left()}


@app.post("/api/apply/stop")
def apply_stop():
    engine().stop()
    return {"stopping": True}


@app.post("/api/apply/resume")
def apply_resume(body: ResumeIn):
    engine().resume(body.answer)
    return {"resumed": True}


@app.post("/api/apply/skip")
def apply_skip():
    engine().skip()
    return {"skipping": True}


@app.get("/api/apply/proof/{app_id}")
def apply_proof(app_id: int):
    row = store().db.execute("SELECT proof FROM applications WHERE id = ?", (app_id,)).fetchone()
    if row is None or not row["proof"]:
        raise HTTPException(404, "no screenshot")
    path = (ROOT / row["proof"]).resolve()
    if ROOT.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "no screenshot")
    return FileResponse(str(path))


@app.get("/api/skills")
def skills():
    """Resume skills ranked most-done first, and what MERN / Python jobs ask for."""
    from ..skill import report_for
    try:
        return report_for(ROOT, cfg(), store())
    except Exception as e:  # noqa: BLE001 - no resume: an empty panel, not a 500
        return {"skills": [], "tracks": [], "error": f"{type(e).__name__}: {e}"[:200]}


@app.get("/api/profile")
def profile():
    c = cfg()
    cache = ROOT / ".resume_details.json"
    if cache.exists():
        cached = json.loads(cache.read_text())
        if cached.get("name"):          # only a real parse is worth keeping
            return cached
    try:
        text = extract_text(ROOT / c["resume_path"])
    except Exception as e:  # noqa: BLE001 - no resume at all
        return {"name": "", "headline": "", "location": "", "experience": [],
                "error": f"{type(e).__name__}: {e}"[:200]}

    # Reading a name off a resume does not need a model. Parse locally first so
    # the panel is populated with scoring off, then let a model refine it.
    details = parse_details(text)
    try:
        scorer = get_scorer(c)
        if scorer is not None and hasattr(scorer, "complete"):
            better = build_details(text, scorer)
            if better.get("name"):
                details = better
    except Exception as e:  # noqa: BLE001 - keep the local parse, note why
        details["error"] = f"{type(e).__name__}: {e}"[:200]
    if details.get("name"):
        cache.write_text(json.dumps(details))
    return details


@app.get("/api/state")
def state():
    c, s = cfg(), store()
    rows = s.db.execute(
        """SELECT id, company, title, url, location, score, reason, domain, source,
                  breakdown, posted_at, first_seen, closed_at, experience, role, role_rank, role_bonus,
                  work_mode, employment_type, salary, closes_at, first_posted, skills, skills_nice,
                  (SELECT a.status FROM applications a WHERE a.job_id = jobs.id
                   ORDER BY a.updated_at DESC LIMIT 1) AS app_status
           FROM jobs
           WHERE closed_at IS NULL          -- an expired posting is not a job
           ORDER BY score + role_bonus DESC NULLS LAST, role_rank, company, title"""
    ).fetchall()
    jobs = _mosaic([dict(r) for r in rows], limit=4000)
    scored = [j for j in jobs if j["score"] is not None]
    threshold = c.get("llm", {}).get("min_score", 6)
    # Companies tile: boards read successfully out of every company in the DB;
    # its tooltip adds how many of those have a board Job Radar can read.
    listed = {e["name"] for e in c.get("companies", [])}
    read = listed & set(s.board_ages())
    return {
        "jobs": jobs,
        "companies": [e["name"] for e in c.get("companies", [])],
        "crawls": s.recent_crawls(8),
        "stats": {
            "crawled": len(read),
            "listed": len(listed),
            "in_db": s.db.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
            "checked": len(scored),
            "total": len(jobs),
            "closed": s.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE closed_at IS NOT NULL").fetchone()[0],
            "would_hire": len([j for j in scored if j["score"] >= threshold]),
            "avg": round(sum(j["score"] for j in scored) / len(scored) / 10, 2) if scored else 0,
            "threshold": threshold,
        },
        "scanning": _state["scanning"],
        "scan_days": _state.get("days", 0),
        "scan_by": _state.get("by", "posted"),
        "scan_started": _state.get("started", 0),
        "scoring": c.get("llm", {}).get("provider", "none") not in ("none", None, ""),
        "sync": cloud.enabled(),     # Supabase set up: the page shows Sync buttons
    }


def _mosaic(jobs: list[dict], limit: int) -> list[dict]:
    """Round-robin the jobs across companies.

    Straight SQL order groups every Stripe role together, which reads as a block
    of identical logos. Dealing one job per company at a time gives the grid its
    mosaic look and puts every company on screen early. Scored jobs are dealt
    first so results stay visible near the top.
    """
    from collections import OrderedDict, deque

    buckets: OrderedDict[str, deque] = OrderedDict()
    for j in sorted(jobs, key=lambda x: (x["score"] is None, -(x["score"] or 0))):
        buckets.setdefault(j["company"], deque()).append(j)

    out: list[dict] = []
    while buckets and len(out) < limit:
        for company in list(buckets):
            if not buckets[company]:
                del buckets[company]
                continue
            out.append(buckets[company].popleft())
            if len(out) >= limit:
                break
    return out


def _scan_events(limit: int, full: bool = False, days: int = 0, smart: bool = False,
                 by: str = "posted"):
    """Generator of SSE events. Fetching and scoring run side by side: one
    thread fetches every company and saves the jobs a group at a time, a
    second scores whatever has been saved, so neither waits on the other.
    days: only jobs dated in the last `days` days are scored (the page's date
    filter); every job is still saved, so none looks closed. by: which date -
    "posted" (when the job site says it went up) or "added" (when Job Radar
    saved it)."""
    by = "added" if by == "added" else "posted"
    date_col = "first_seen" if by == "added" else "posted_at"
    c = cfg()
    started = time.time()
    q: queue.Queue = queue.Queue()

    def emit(kind, **data):
        msg = _sse({"type": kind, **data})
        with _lock:                      # a page joining now sees this once: in its snapshot or after
            _track(kind, data)
            for f in _followers:
                f.put(msg)
            q.put(msg)

    saved = threading.Event()        # a group was saved: there may be jobs to score
    pushed = [0]                     # milestones already pushed to Supabase; -1 once the end was
    fetched_all = threading.Event()  # no more groups are coming
    halt = threading.Event()         # the scan failed: scoring stops too
    desc: dict[str, str] = {}        # descriptions read this scan, for the scorer
    prog = {"batch": 0, "batches": 1, "scored": 0}

    def score_loop():
        # sqlite3 connections are bound to the thread that created them, so
        # scoring opens its own rather than sharing the fetch thread's.
        s = store()
        tried: set[str] = set()      # one try per scan; a job the model drops waits for the next
        try:
            scorer = get_scorer(c)
            prof = get_profile(c, scorer)
            # A batched backend (Cursor) judges many postings per agent run, so
            # chunk; a per-job backend gets chunks of one and behaves as before.
            batched = hasattr(scorer, "score_batch")
            per = int(c.get("llm", {}).get("batch_size", getattr(scorer, "batch_size", 25)))
            while not halt.is_set():
                # Read before querying: a group saved after this is caught next pass.
                last = fetched_all.is_set()
                rows = [r for r in s.unscored(limit) if r["id"] not in tried]
                if days:
                    since = time.time() - days * 86400
                    rows = [r for r in rows if (r[date_col] or 0) >= since]
                if not rows:
                    if last:
                        return
                    saved.wait(5)
                    saved.clear()
                    continue
                tried.update(r["id"] for r in rows)
                emit("scoring", count=len(rows), backlog=s.unscored_count(),
                     batch=prog["batch"], batches=prog["batches"])
                chunks = ([rows[i:i + per] for i in range(0, len(rows), per)]
                          if batched else [[r] for r in rows])
                for group in chunks:
                    if halt.is_set():
                        return
                    payload = []
                    for row in group:
                        job = dict(row)
                        job["description"] = desc.get(row["id"]) or row["description"] or ""
                        payload.append(job)
                    emit("looking", id=group[0]["id"], company=group[0]["company"],
                         title=(f"scoring {len(group)} jobs" if len(group) > 1
                                else group[0]["title"]),
                         domain=group[0]["domain"] or "")
                    if batched:
                        results = scorer.score_batch(prof, payload)
                    else:
                        results = {group[0]["id"]: scorer.score(prof, payload[0])}
                    for row in group:
                        if row["id"] not in results:
                            continue            # dropped by the model: retried next run
                        score, reason, breakdown = results[row["id"]]
                        # Same code-enforced gates as the CLI scan.
                        score, reason = apply_cap(score, row["title"], reason)
                        score, reason = apply_relevance_cap(score, breakdown, reason)
                        s.save_score(row["id"], score, reason, breakdown)
                        prog["scored"] += 1
                        emit("scored", id=row["id"], score=score, reason=reason,
                             breakdown=breakdown, company=row["company"], title=row["title"],
                             domain=row["domain"] or "", url=row["url"] or "")
        except (RateLimited, CursorError) as e:
            # Out of quota: fetching carries on so every job is found; the rest
            # get scored on a later run.
            emit("throttled", message=str(e), scored=prog["scored"])
        except Exception as e:  # noqa: BLE001 - fetching carries on without scores
            emit("error", message=f"scoring stopped: {type(e).__name__}: {e}"[:300])

    report = details_report(c)       # every posting this scan reads, per board

    def work():
        s = store()
        crawl = None
        scoring = None
        try:
            # Same rules as cmd_scan: skip boards read within refresh_hours,
            # unless full (the web Scan button always asks for full).
            fresh = set() if full or smart else s.fresh_boards(float(c.get("refresh_hours", 0) or 0))
            entries = boards_due(c, s, fresh, full, smart=smart)
            crawl = start_crawl(c, s, "web", fresh, entries)
            size = int(c.get("scan_batch", 50) or 50)
            prog["batches"] = max(1, -(-len(entries) // size))
            push_every = int(c.get("cloud_push_every", 25) or 0)
            if c.get("llm", {}).get("provider", "none") != "none":
                scoring = threading.Thread(target=score_loop, daemon=True, name="scan-score")
                scoring.start()
            checked = 0
            pushed[0] = 0

            def begin():
                prog["batch"] += 1
                k = prog["batch"]
                first = (k - 1) * size + 1
                emit("batch", index=k, count=prog["batches"],
                     companies=min(size, len(entries) - first + 1), first=first,
                     last=min(k * size, len(entries)), total=len(entries))

            def save(group):
                """Filter and save one group of fetched companies (scan_batch,
                default 50), so results show up group by group."""
                nonlocal checked
                k = prog["batch"]
                all_jobs, healthy, counts = [], [], {}
                for entry, jobs, err in group:
                    if not err:
                        healthy.append(entry["name"])
                        counts[entry["name"]] = len(jobs)
                        all_jobs.extend(jobs)
                disc = c.get("discovery", {})
                if k == 1 and disc.get("enabled"):
                    jobs, _ = sources.discover(disc.get("queries", []), disc.get("max_per_query", 40))
                    all_jobs.extend(jobs)
                    emit("fetch", company="discovery", count=len(jobs), error="")

                # a new job is added now, so only a posting-date range drops any
                kept = select_jobs(all_jobs, c, s, days if by == "posted" else 0, report=report)
                for j in kept:
                    desc[j["id"]] = j["description"]
                new = s.upsert(kept)
                closed = s.mark_closed(healthy)
                s.expire_old(float(c.get("expire_after_days", 45) or 0))
                for name in healthy:
                    s.mark_fetched(name, counts[name])
                s.link_applications()
                s.add_to_crawl(crawl, ok=len(healthy), failed=len(group) - len(healthy),
                               new_jobs=len(new), closed_jobs=len(closed))
                checked += len(group)
                # Supabase gets the scan's jobs at its milestones (cloud_push_every,
                # default 25%), not after every group - and the last one comes at
                # the end, after scoring. This page reads jobradar.db: it shows
                # every group the moment it is saved either way.
                step = cloud.milestone(checked, len(entries), push_every)
                if step > pushed[0] and checked < len(entries):
                    pushed[0] = step
                    push_soon(meta=False)     # jobs only: the page facts go once, at the end
                emit("fetched", new=len(new), closed=len(closed), total=len(kept),
                     skipped=len(fresh), batch=k, batches=prog["batches"],
                     checked=checked, due=len(entries))
                saved.set()

            # One click walks every company. Every fetch slot stays busy for the
            # whole scan, fast and slow sites in their own queues (fetch_boards),
            # and saving a group overlaps fetching the next.
            group = []
            lanes: dict = {}
            boards = fetch_boards(entries, c, s, lanes)
            try:
                for entry, jobs, err in boards:
                    if not group:
                        begin()
                    group.append((entry, jobs, err))
                    emit("fetch", company=entry["name"], count=len(jobs), error=err or "")
                    if len(group) == size:
                        save(group)
                        group = []
            finally:
                boards.close()            # a failed scan stops the queued reads at once
            if group or not entries:
                if not entries:
                    begin()
                save(group)

            fetched_all.set()
            saved.set()
            if scoring is not None:
                scoring.join()
            emit("lanes", fast=lanes.get("fast", 0), slow=lanes.get("slow", 0) + lanes.get("moved", 0),
                 moved=lanes.get("moved", 0))
            emit("details", line=report.line(), **report.summary())
            push_soon()                   # the end: the last groups and every score given
            pushed[0] = -1
            print(f"scan: {report.line()}", flush=True)
            emit("done", scored=prog["scored"], elapsed=round(time.time() - started, 1))
        except Exception as e:  # noqa: BLE001 - always close the stream cleanly
            halt.set()
            emit("error", message=f"{type(e).__name__}: {e}"[:300])
        finally:
            fetched_all.set()
            saved.set()
            if scoring is not None:
                scoring.join()
            if crawl is not None:
                s.finish_crawl(crawl)
            if pushed[0] != -1:
                push_soon()               # a scan that failed part-way: what it saved still goes
            with _lock:
                _state["scanning"] = False
                for f in _followers:
                    f.put(None)
                _followers.clear()
            q.put(None)

    # Decided under the lock, answered outside it: emit takes the lock for every
    # event, so it must never stay held while a page has yet to read an answer.
    with _lock:
        busy = _state["scanning"]
        if not busy:
            _state["scanning"] = True
            _state["started"] = started
            _state["days"] = days        # the page's time range, locked until done
            _state["by"] = by
            _progress.clear()
            _progress.update(started=started, days=days, read=0, new_jobs=0, last={})
    if busy:
        yield _sse({"type": "error", "message": "a scan is already running"})
        return

    threading.Thread(target=work, daemon=True).start()
    while True:
        item = q.get()
        if item is None:
            break
        yield item


def _follow_events():
    """The running scan for a page that joins it late: first a snapshot of
    where it is, then every event /api/scan sends from then on. Ends with
    "idle", also at once when no scan is running."""
    mine: queue.Queue = queue.Queue()
    with _lock:
        running = _state["scanning"]
        if running:
            _followers.append(mine)
            snap = {"type": "snapshot", "started": _progress["started"], "days": _progress["days"],
                    "read": _progress["read"], "new_jobs": _progress["new_jobs"],
                    "events": list(_progress["last"].values())}
    try:
        if running:
            yield _sse(snap)
            while (item := mine.get()) is not None:
                yield item
        yield _sse({"type": "idle"})
    finally:
        with _lock:
            if mine in _followers:
                _followers.remove(mine)


@app.get("/api/search")
def search(q: str = "", limit: int = 4000):
    """Full-text search across title, company, location and description.

    Descriptions are far too large to ship to the browser (thousands of jobs
    x several KB), so matching happens in SQLite and only the ids come back.
    Every word must match somewhere, so extra words narrow the result.
    """
    words = [w for w in q.lower().split() if w][:6]
    if not words:
        return {"ids": None}          # null means "no query", not "no matches"
    s = store()
    clauses = " AND ".join(
        "(LOWER(title) LIKE ? OR LOWER(company) LIKE ? OR LOWER(location) LIKE ?"
        " OR LOWER(COALESCE(description,'')) LIKE ?)" for _ in words)
    params: list[str] = []
    for w in words:
        params.extend([f"%{w}%"] * 4)
    rows = s.db.execute(
        f"SELECT id FROM jobs WHERE closed_at IS NULL AND {clauses} LIMIT ?",
        (*params, limit),
    ).fetchall()
    return {"ids": [r["id"] for r in rows]}


@app.get("/api/scan")
def scan(limit: int = 120, full: bool = False, days: int = 0, smart: bool = False,
         by: str = "posted"):
    return StreamingResponse(
        _scan_events(limit, full, days, smart, by),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/scan/follow")
def scan_follow():
    """Join a scan that is already running: after a reload, from another tab,
    or the timer's scan."""
    return StreamingResponse(
        _follow_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- scan and email while the app is open ---------------------------------------

AUTO_FILE = ROOT / ".auto_email.json"     # when the last round started


def _log(line: str) -> None:
    """To the start.bat window and to jobradar.log, where the CLI runs log too."""
    stamped = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}"
    print(stamped, flush=True)
    try:
        with open(ROOT / "jobradar.log", "a", encoding="utf-8") as f:
            f.write(stamped + "\n")
    except OSError:
        pass


def _auto_every() -> float:
    """Hours between rounds: auto_email.every_hours in config.yaml, 2 when not
    set, 0 for off. Read every time, so an edit applies without a restart."""
    return float((cfg().get("auto_email") or {}).get("every_hours", 2) or 0)


def _auto_last() -> float:
    try:
        return float(json.loads(AUTO_FILE.read_text())["last"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def _auto_due() -> bool:
    every = _auto_every()
    return every > 0 and time.time() - _auto_last() >= every * 3600


def _auto_round() -> str:
    """What `run.sh run --new-only` does: scan the boards that are due, then
    email the openings that are new since the last email."""
    with _lock:
        busy = _state["scanning"]
    if busy:
        _log("auto: a scan from the page is running; emailing when it ends")
    else:
        _log("auto: scanning")
        for _ in _scan_events(limit=3000):    # the page's scan, nobody watching
            pass
    while _state["scanning"]:
        time.sleep(10)
    return cmd_digest(cfg(), store(), 7, dry_run=False, new_only=True)


def _auto_loop() -> None:
    """Scan and email every auto_email.every_hours while the web app runs. The
    first round starts at once unless one started within that time, so a
    restart does not scan again."""
    while True:
        try:
            if _auto_due():
                started = time.time()
                try:
                    _log("auto: " + _auto_round())
                finally:
                    # Also after a failure: retry at the next round, not every minute.
                    AUTO_FILE.write_text(json.dumps({"last": started}))
        except Exception as e:  # noqa: BLE001 - one bad round must not end the timer
            _log(f"auto: scan and email failed: {type(e).__name__}: {e}")
        time.sleep(60)
