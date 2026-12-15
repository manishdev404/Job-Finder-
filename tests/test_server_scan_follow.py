"""A page that joins a running scan late (a reload, another tab, the timer's
scan) must see where it is: the batch, the companies in it, how many of them
are read. Then it gets every later event, none lost and none twice."""
import json, os, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jobradar.web.server as srv
from jobradar.store import Store

NAMES = [f"Co{i}" for i in range(7)] + ["Gate"]
gate = threading.Event()             # holds the last company until the page has joined


def fetch(entry):
    if entry["name"] == "Gate":
        assert gate.wait(10), "the test never let the scan finish"
    jobs = [{"id": f"{entry['name']}-{i}", "company": entry["name"], "title": f"Engineer {i}",
             "url": "u", "location": "Remote", "posted_at": None, "source": "greenhouse",
             "description": "python react", "domain": ""} for i in range(2)]
    return jobs, None


srv.sources.fetch_company = fetch
srv.sources.discover = lambda q, n: ([], [])
srv.cfg = lambda: {
    "companies": [{"name": n, "board": "greenhouse", "slug": n.lower()} for n in NAMES],
    "discovery": {"enabled": False},
    "filters": {},
    "llm": {"provider": "none"},
    "scan_batch": 5,
    "fetch_concurrency": 4,
    "resume_path": "resume.example.txt",
}
tmp = Path(tempfile.mkdtemp()) / "t.db"
srv.store = lambda: Store(tmp)


def parse(chunk):
    return [json.loads(line[6:]) for line in chunk.splitlines() if line.startswith("data: ")]


# --- no scan running: told so at once ----------------------------------------
assert [e["type"] for c in srv._follow_events() for e in parse(c)] == ["idle"]

# --- the scan that pressed Scan ------------------------------------------------
main: list = []
starter = threading.Thread(target=lambda: [main.extend(parse(c)) for c in srv._scan_events(limit=100)])
starter.start()

# wait until batch 1 (5 companies) is saved and batch 2 has read 2 of its 3
deadline = time.time() + 10
while time.time() < deadline:
    with srv._lock:
        last = srv._progress.get("last", {})
        if last.get("batch", {}).get("index") == 2 and srv._progress["read"] == 2:
            break
    time.sleep(0.01)
else:
    raise AssertionError(f"scan never reached batch 2: {srv._progress}")

# --- a page joins late ---------------------------------------------------------
follow = srv._follow_events()
snap = parse(next(follow))[0]
assert snap["type"] == "snapshot", snap
batch = next(e for e in snap["events"] if e["type"] == "batch")
assert (batch["index"], batch["count"], batch["first"], batch["last"], batch["total"]) == (2, 2, 6, 8, 8), batch
assert snap["read"] == 2, snap
assert snap["new_jobs"] == 10, snap   # batch 1: 5 companies x 2 jobs
fetched = next(e for e in snap["events"] if e["type"] == "fetched")
assert (fetched["checked"], fetched["due"]) == (5, 8), fetched
assert abs(snap["started"] - srv._state["started"]) < 1e-6
types = [e["type"] for e in snap["events"]]
assert types.index("batch") < types.index("fetch"), types   # in the order they last came
assert "done" not in types, types

gate.set()
later = [e for c in follow for e in parse(c)]
starter.join(10)
assert not starter.is_alive()

assert later[-1]["type"] == "idle", later
assert later[-2]["type"] == "done", later
# the page gets exactly the starting tab's events from the snapshot on
assert later[:-1] == main[-(len(later) - 1):], (later, main)
assert [e["company"] for e in later if e["type"] == "fetch"] == ["Gate"], later
assert srv._followers == [], "a finished scan must drop its followers"
assert srv._state["scanning"] is False
print("follow a running scan PASS")
