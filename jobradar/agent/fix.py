"""Give every company whose reader finds nothing a reader that works.

    python -m jobradar.agent.fix                 # browser only: no AI, no tokens
    python -m jobradar.agent.fix --ai            # then the AI agent, within the budget
    python -m jobradar.agent.fix --limit 50      # a slice first

Crawler first, AI last. For each enabled `page` company whose board last
gave 0 jobs:

  1. browser   open its careers page in headless Chromium; read any hosted
               board it embeds or calls, JobPosting data, job links   (free)
  2. AI agent  only with --ai, only if the browser found nothing, only
               while the daily token budget allows                  (tokens)

What is applied to the company - and only when it was checked to work:
  hosted board (Greenhouse, Lever, Workday, Keka...)  -> that board
  a page the plain reader can read                    -> page, that URL
  a page that needs a browser to show its jobs        -> browser, that URL
  domain for sale                                     -> disabled
Not applied, only noted: bot walls, unreachable sites (may be temporary),
jobs only the AI could pick out (no AI on every scan), APIs.

Every change is logged to agent-pilot/fix-changes.jsonl with the old value,
and jobradar.db is backed up before the first change, so all of it can be
undone. Companies done are not retried for 30 days.
"""
from __future__ import annotations

import argparse
import json
import queue
import sqlite3
import threading
import time
from pathlib import Path

import yaml

from .. import sources
from ..budget import Budget
from ..companies import careers_url
from ..llm import LLM
from . import graph
from .browse import Browser
from .pilot import Capped, repeatable

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "agent-pilot"
TAG = "crawl agent"
# Bumped when the rules get better, so companies checked under older rules
# are checked again instead of waiting out RETRY_DAYS.
RULES = "rules 2"
RETRY_DAYS = 30


class NoAI:
    def can_afford(self, tokens: int) -> bool:
        return False

    def record(self, tokens: int) -> None:
        pass


def todo(db: sqlite3.Connection, limit: int, use_ai: bool = False) -> list[dict]:
    """Companies to check. One checked in the last RETRY_DAYS is skipped -
    except that an AI run still takes those only the browser has tried."""
    cutoff = time.time() - RETRY_DAYS * 86400
    rows = db.execute(
        "SELECT c.id, c.name, c.slug, c.domain, c.note, c.checked_at FROM companies c "
        "JOIN boards b ON b.company = c.name "
        "WHERE c.enabled = 1 AND c.board = 'page' AND b.job_count = 0 AND c.slug LIKE 'http%' "
        "ORDER BY c.id").fetchall()
    def recent(note, checked):
        return (f"{TAG} ({RULES})" in (note or "") and (checked or 0) > cutoff
                and (not use_ai or "(ai)" in note))
    out = [{"id": r[0], "name": r[1], "url": r[2], "domain": r[3] or ""} for r in rows
           if not recent(r[4], r[5])]
    return out[:limit] if limit else out


def decide(name: str, s: dict) -> dict:
    """What to do with one company, from the agent's result. The rules are
    the module docstring's table; each returns why."""
    verdict, jobs = s.get("verdict", ""), s.get("jobs") or []
    if verdict == "dead: domain for sale":
        return {"do": "disable", "why": "domain for sale"}
    if not jobs:
        return {"do": "note", "why": verdict}
    method, rec = s.get("method"), s.get("recipe") or {}
    if method == "ats":
        return {"do": "board", "board": rec["board"], "slug": rec["slug"],
                "why": f"{rec['board']} board found on its careers page ({len(jobs)} jobs)"}
    if method == "page":
        how = repeatable(name, "page", rec, len(jobs))
        if how.startswith("free"):
            return {"do": "board", "board": "page", "slug": rec["url"],
                    "why": f"plain reader works on {rec['url']} ({len(jobs)} jobs)"}
        return {"do": "board", "board": "browser", "slug": rec["url"],
                "why": f"jobs show only in a browser ({len(jobs)} jobs)"}
    return {"do": "note", "why": f"jobs found only by the AI ({method}); not repeatable without it"}


def apply(db: sqlite3.Connection, c: dict, d: dict, log) -> dict:
    """Make the change and log it; returns the decision as finally taken."""
    now = time.time()
    old = db.execute("SELECT board, slug, careers_url, enabled, note FROM companies WHERE id = ?",
                     (c["id"],)).fetchone()
    if d["do"] == "board":
        clash = db.execute("SELECT name FROM companies WHERE board = ? AND lower(slug) = lower(?) "
                           "AND id <> ? AND enabled = 1", (d["board"], d["slug"], c["id"])).fetchone()
        if clash:                                     # already read under another name
            d = {"do": "note", "why": f"board already read as '{clash[0]}'"}
    if d["do"] == "board":
        db.execute("UPDATE companies SET board = ?, slug = ?, careers_url = ?, note = ?, checked_at = ? "
                   "WHERE id = ?", (d["board"], d["slug"], careers_url(d["board"], d["slug"]) or d["slug"],
                                    f"{TAG} ({RULES}): {d['why']}", now, c["id"]))
        db.execute("DELETE FROM boards WHERE company = ?", (c["name"],))   # first in line next scan
    elif d["do"] == "disable":
        db.execute("UPDATE companies SET enabled = 0, note = ?, checked_at = ? WHERE id = ?",
                   (f"{TAG} ({RULES}): {d['why']}", now, c["id"]))
    else:
        db.execute("UPDATE companies SET note = ?, checked_at = ? WHERE id = ?",
                   (f"{TAG} ({RULES}): checked, no change ({d['why'][:80]})", now, c["id"]))
    db.commit()
    log({"ts": now, "id": c["id"], "name": c["name"], **d,
         "old": dict(zip(("board", "slug", "careers_url", "enabled", "note"), old))})
    return d


def backup(db_path: Path) -> Path:
    dst = db_path.with_name(f"jobradar.backup-before-agent-fix-{time.strftime('%Y-%m-%d-%H%M')}.db")
    src, out = sqlite3.connect(db_path, timeout=30), sqlite3.connect(dst)
    src.backup(out)
    out.close()
    src.close()
    return dst


def run(limit: int, workers: int, use_ai: bool, leave: int) -> dict:
    OUT.mkdir(exist_ok=True)
    db_path = ROOT / "jobradar.db"
    work = todo(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True), limit, use_ai)
    print(f"{len(work)} companies to check ({'browser, then AI' if use_ai else 'browser only, no AI'})",
          flush=True)
    if not work:
        return {}
    print(f"backup: {backup(db_path).name}", flush=True)
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())["llm"]
    llm = LLM(cfg["provider"], cfg["model"], cfg.get("model_params")) if use_ai else None
    q: queue.Queue = queue.Queue()
    for c in work:
        q.put(c)
    lock = threading.Lock()
    tally: dict[str, int] = {}
    done = [0]
    logf = (OUT / "fix-changes.jsonl").open("a")

    def log(rec):
        with lock:
            logf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            logf.flush()

    def worker():
        db = sqlite3.connect(db_path, timeout=60)
        budget = (Capped(Budget(db, cfg.get("daily_token_limit", 90000)), leave) if use_ai else NoAI())
        browser = Browser()
        try:
            while True:
                try:
                    c = q.get_nowait()
                except queue.Empty:
                    return
                tab = browser.tab()
                try:
                    s = graph.run(tab, llm, budget, c, max_steps=4)
                    if s.get("verdict", "").startswith("not tried") and not use_ai:
                        s["verdict"] = "browser found nothing"
                except Exception as e:  # noqa: BLE001 - one odd site must not stop the run
                    s = {"verdict": f"crashed: {type(e).__name__}"}
                    try:
                        browser.close()
                    except Exception:  # noqa: BLE001
                        pass
                    browser = Browser()
                finally:
                    tab.close()
                d = decide(c["name"], s)
                if s.get("steps"):
                    d["why"] += " (ai)"           # the AI has had its try: not again for a while
                d["tokens"] = s.get("tokens", 0)
                d = apply(db, c, d, log)
                with lock:
                    key = d["do"] if d["do"] != "board" else f"board: {d['board'] if d['board'] in ('page', 'browser') else 'hosted'}"
                    tally[key] = tally.get(key, 0) + 1
                    done[0] += 1
                    print(f"[{done[0]}/{len(work)}] {c['name'][:38]:38} {d['do']:8} {d['why'][:70]}",
                          flush=True)
        finally:
            browser.close()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    logf.close()
    print("\n" + ", ".join(f"{k}: {v}" for k, v in sorted(tally.items())), flush=True)
    return tally


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--limit", type=int, default=0, help="at most this many companies (0 = all)")
    p.add_argument("--workers", type=int, default=2, help="browsers at once (each ~200 MB)")
    p.add_argument("--ai", action="store_true", help="let the AI agent try what the browser cannot")
    p.add_argument("--leave", type=int, default=8000, help="tokens left for the day's scans")
    a = p.parse_args()
    run(a.limit, a.workers, a.ai, a.leave)


if __name__ == "__main__":
    main()
