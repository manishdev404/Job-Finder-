"""Copy the laptop's data to Supabase, so the web app on Vercel can show it.

The laptop stays the only writer: jobradar.db is the working copy, and this
module pushes its companies, jobs and application history to the Supabase
tables in supabase/schema.sql, plus a few page facts (company list, crawls,
resume profile and skills) as `meta` rows.

Only rows that changed since their last successful push are sent: the hash of
every pushed row is kept in the local `cloud_pushed` table. A push that fails
(no network, Supabase down) records nothing, so the same rows go again on the
next sync - that is the retry. Rows deleted locally are deleted there too.

Set SUPABASE_URL and SUPABASE_SECRET_KEY in .env to turn it on. Every
scan then syncs jobs by itself; the web page's Sync buttons and
`./start.sh sync` push whatever is pending.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from urllib.parse import quote

import requests

# Columns pushed per table, and the key that identifies a row. Jobs leave out
# last_seen / notified / alerted: they change on every scan or email and the
# web app never shows them, so including them would re-send every job each time.
TABLES: dict[str, dict] = {
    "companies": {
        "key": ("id",),
        "cols": ("id", "name", "board", "slug", "careers_url", "domain", "source", "enabled",
                 "note", "india_jobs", "india_tech_jobs", "checked_at", "added_at"),
        "batch": 1000,
    },
    "jobs": {
        "key": ("id",),
        "cols": ("id", "company", "title", "url", "location", "source", "posted_at",
                 "first_seen", "closed_at", "score", "reason", "domain", "breakdown",
                 "description", "experience", "role", "role_rank", "role_bonus", "work_mode",
                 "employment_type", "salary", "closes_at", "first_posted", "years_min",
                 "years_max", "skills", "skills_nice"),
        "batch": 200,          # descriptions run to 20 KB each
    },
    "applications": {
        "key": ("id",),
        "cols": ("id", "job_id", "company", "title", "url", "status", "applied_at", "updated_at",
                 "notes", "source", "location", "experience", "skills", "applied_by", "resume",
                 "proof", "queued_at"),
        "batch": 1000,
    },
    "application_events": {
        "key": ("app_id", "status", "at"),
        "cols": ("app_id", "status", "at"),
        "batch": 1000,
    },
}

# What each button pushes. "jobs" brings the application history along: a
# status set on a job lives in applications.
GROUPS = {
    "companies": ("companies",),
    "jobs": ("jobs", "applications", "application_events"),
}

_lock = threading.Lock()            # one sync at a time, whoever asked
_status: dict = {"running": False, "last": {}, "error": "", "at": 0.0}


class CloudError(RuntimeError):
    pass


def settings() -> tuple[str, str]:
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    key = (os.environ.get("SUPABASE_SECRET_KEY")             # sb_secret_... (newer projects)
           or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")    # service_role JWT (older ones)
           or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    return url, key


def enabled() -> bool:
    url, key = settings()
    return bool(url and key)


def status() -> dict:
    return {"enabled": enabled(), **_status}


# --- Supabase REST (PostgREST); requests only, no extra package ---------------

def _headers(extra: dict | None = None) -> dict:
    _, key = settings()
    h = {"apikey": key, "Content-Type": "application/json"}
    if not key.startswith("sb_"):
        # an older service_role key is a JWT and goes as the bearer too; a newer
        # sb_secret_ key is not a JWT and goes in apikey only
        h["Authorization"] = f"Bearer {key}"
    h.update(extra or {})
    return h


def _call(method: str, path: str, body=None, prefer: str = "") -> None:
    url, _ = settings()
    try:
        r = requests.request(method, f"{url}/rest/v1/{path}", timeout=60,
                             headers=_headers({"Prefer": prefer} if prefer else None),
                             data=None if body is None else json.dumps(body))
    except requests.RequestException as e:
        raise CloudError(f"Supabase unreachable: {type(e).__name__}") from e
    if r.status_code >= 300:
        hint = ""
        if r.status_code == 404 or "does not exist" in r.text:
            hint = " - run supabase/schema.sql in the Supabase SQL Editor first"
        raise CloudError(f"Supabase {method} {path.split('?')[0]}: {r.status_code} "
                         f"{r.text[:200]}{hint}")


def _upsert(table: str, rows: list[dict], key: tuple[str, ...]) -> None:
    _call("POST", f"{table}?on_conflict={','.join(key)}", rows,
          prefer="resolution=merge-duplicates,return=minimal")


def _pg_value(v: str) -> str:
    # PostgREST filter value: double quotes keep commas and dots literal
    return quote('"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"', safe="")


def _delete(table: str, key: tuple[str, ...], keys: list[str]) -> None:
    if len(key) == 1:
        for i in range(0, len(keys), 100):
            part = ",".join(_pg_value(k) for k in keys[i:i + 100])
            _call("DELETE", f"{table}?{key[0]}=in.({part})")
        return
    for k in keys:                       # composite keys: few, one call each
        parts = k.split("|")
        _call("DELETE", table + "?" + "&".join(
            f"{col}=eq.{_pg_value(v)}" for col, v in zip(key, parts)))


# --- change tracking -------------------------------------------------------------

def _ensure_table(store) -> None:
    store.db.execute("""CREATE TABLE IF NOT EXISTS cloud_pushed (
        tbl TEXT NOT NULL, key TEXT NOT NULL, hash TEXT NOT NULL,
        PRIMARY KEY (tbl, key))""")


def _keystr(row: dict, key: tuple[str, ...]) -> str:
    return "|".join(repr(row[k]) if isinstance(row[k], float) else str(row[k]) for k in key)


def _hash(row: dict) -> str:
    return hashlib.sha1(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()


def pending(store, table: str) -> tuple[list[dict], list[str], dict[str, str]]:
    """(rows to push, keys to delete, hash of each row to push)."""
    _ensure_table(store)
    spec = TABLES[table]
    pushed = {r["key"]: r["hash"] for r in store.db.execute(
        "SELECT key, hash FROM cloud_pushed WHERE tbl = ?", (table,))}
    rows, hashes, seen = [], {}, set()
    for r in store.db.execute(f"SELECT {', '.join(spec['cols'])} FROM {table}"):
        row = dict(r)
        k = _keystr(row, spec["key"])
        seen.add(k)
        h = _hash(row)
        if pushed.get(k) != h:
            rows.append(row)
            hashes[k] = h
    gone = [k for k in pushed if k not in seen]
    return rows, gone, hashes


def push_table(store, table: str) -> dict:
    spec = TABLES[table]
    rows, gone, hashes = pending(store, table)
    n = spec["batch"]
    for i in range(0, len(rows), n):
        part = rows[i:i + n]
        _upsert(table, part, spec["key"])
        # Recorded batch by batch: a failure halfway keeps what already went.
        store.db.executemany(
            "INSERT OR REPLACE INTO cloud_pushed (tbl, key, hash) VALUES (?, ?, ?)",
            [(table, k, hashes[k]) for k in (_keystr(r, spec["key"]) for r in part)])
        store.db.commit()
    if gone:
        _delete(table, spec["key"], gone)
        store.db.executemany("DELETE FROM cloud_pushed WHERE tbl = ? AND key = ?",
                             [(table, k) for k in gone])
        store.db.commit()
    return {"pushed": len(rows), "deleted": len(gone)}


# --- page facts -------------------------------------------------------------------

def meta_values(root: Path, cfg: dict, store) -> dict[str, object]:
    """What /api/state, /api/profile and /api/skills add around the job rows,
    worked out here because it needs config.yaml and the resume."""
    listed = {e["name"] for e in cfg.get("companies", [])}
    out: dict[str, object] = {
        "state": {
            "companies": [e["name"] for e in cfg.get("companies", [])],
            "crawls": store.recent_crawls(8),
            "crawled": len(listed & set(store.board_ages())),
            "listed": len(listed),
            "threshold": cfg.get("llm", {}).get("min_score", 6),
            "scoring": cfg.get("llm", {}).get("provider", "none") not in ("none", None, ""),
            "synced_at": time.time(),
        },
    }
    cache = root / ".resume_details.json"
    try:
        prof = json.loads(cache.read_text())
        if prof.get("name"):
            out["profile"] = prof
    except (OSError, ValueError):
        pass
    try:
        from .skill import report_for
        out["skills"] = report_for(root, cfg, store)
    except Exception:  # noqa: BLE001 - no resume: the online page shows no skills
        pass
    return out


def push_meta(root: Path, cfg: dict, store) -> int:
    _ensure_table(store)
    sent = 0
    for key, value in meta_values(root, cfg, store).items():
        # synced_at always differs; leave it out of the comparison
        h = _hash({k: v for k, v in value.items() if k != "synced_at"}
                  if isinstance(value, dict) else value)
        old = store.db.execute("SELECT hash FROM cloud_pushed WHERE tbl = 'meta' AND key = ?",
                               (key,)).fetchone()
        if old and old["hash"] == h:
            continue
        _upsert("meta", [{"key": key, "value": value}], ("key",))
        store.db.execute("INSERT OR REPLACE INTO cloud_pushed (tbl, key, hash) "
                         "VALUES ('meta', ?, ?)", (key, h))
        store.db.commit()
        sent += 1
    return sent


# --- what callers use ---------------------------------------------------------------

def sync(root: Path, cfg: dict, store, groups=("companies", "jobs"), full: bool = False) -> dict:
    """Push every pending row of the groups named, then the page facts.
    full: forget what was pushed and send everything again (after the Supabase
    tables were emptied or recreated). Raises CloudError on failure."""
    if not enabled():
        raise CloudError("Supabase is not set up: add SUPABASE_URL and "
                         "SUPABASE_SECRET_KEY to .env")
    with _lock:
        _status.update(running=True, error="")
        try:
            _ensure_table(store)
            result: dict = {}
            for g in groups:
                for table in GROUPS[g]:
                    if full:
                        store.db.execute("DELETE FROM cloud_pushed WHERE tbl = ?", (table,))
                    result[table] = push_table(store, table)
            if full:
                store.db.execute("DELETE FROM cloud_pushed WHERE tbl = 'meta'")
            result["meta"] = push_meta(root, cfg, store)
            _status["last"] = result
            return result
        except CloudError as e:
            _status["error"] = str(e)
            raise
        finally:
            _status.update(running=False, at=time.time())


# Scans call sync_soon after every group they save: it returns at once and one
# background thread pushes, merging requests that arrive while it works.
_wanted: set[str] = set()
_wanted_lock = threading.Lock()
_worker: threading.Thread | None = None


def sync_soon(root: Path, load_cfg, open_store, *groups: str) -> None:
    """load_cfg / open_store: callables, run in the worker thread (sqlite
    connections belong to the thread that opened them)."""
    global _worker
    if not enabled():
        return
    with _wanted_lock:
        _wanted.update(groups or ("jobs",))
        if _worker is not None:          # running: it picks these up next
            return

        def run():
            global _worker
            while True:
                with _wanted_lock:
                    todo = tuple(g for g in GROUPS if g in _wanted)
                    _wanted.clear()
                    if not todo:
                        _worker = None   # under the lock: no request slips past
                        return
                try:
                    sync(root, load_cfg(), open_store(), todo)
                except Exception as e:  # noqa: BLE001 - kept in status; retried next time
                    _status["error"] = f"{type(e).__name__}: {e}"[:300]
                    print(f"cloud sync: {_status['error']}", flush=True)
                    with _wanted_lock:   # pending rows stay pending: the next ask retries
                        _wanted.clear()
                        _worker = None
                    return

        _worker = threading.Thread(target=run, daemon=True, name="cloud-sync")
        _worker.start()
