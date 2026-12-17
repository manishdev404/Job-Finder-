"""Supabase gets a scan's results in a few requests: at 25/50/75% and at the
end, as many rows per request as fit, the page facts once. No network: every
request is recorded instead of sent."""
import os, sys, sqlite3, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar import cloud
from jobradar.store import Store

# --- milestones: 25/50/75 during the scan, the end handled by the caller -----------------
m = [cloud.milestone(done, 200, 25) for done in (0, 49, 50, 99, 100, 149, 150, 199, 200)]
assert m == [0, 0, 1, 1, 2, 2, 3, 3, 4], m
assert cloud.milestone(150, 200, 100) == 0 and cloud.milestone(150, 200, 0) == 0   # only the end
assert cloud.milestone(5, 0, 25) == 0

# a scan of 2,000 companies in groups of 50 pushes 3 times on the way (plus once at the end)
steps, pushed = 0, 0
for checked in range(50, 2001, 50):
    s = cloud.milestone(checked, 2000, 25)
    if s > pushed and checked < 2000:
        pushed, steps = s, steps + 1
assert steps == 3, steps

# --- rows go in as few requests as fit ---------------------------------------------------
small = [{"id": str(i), "title": "SDE", "description": "x" * 500} for i in range(1200)]
assert len(list(cloud._chunks(small, 5000))) == 1                 # was 6 requests of 200
big = [{"id": str(i), "description": "x" * 20_000} for i in range(450)]
parts = list(cloud._chunks(big, 5000))
assert len(parts) == 3 and all(sum(len(str(r)) for r in p) <= cloud.MAX_BYTES for p in parts)
assert [len(p) for p in list(cloud._chunks(small, 500))] == [500, 500, 200]     # row cap still holds
assert list(cloud._chunks([], 10)) == []

# --- a whole sync: count the requests ------------------------------------------------------
sent = []
cloud._upsert = lambda table, rows, key: sent.append((table, len(rows)))
cloud._delete = lambda table, key, keys: sent.append((f"delete {table}", len(keys)))
cloud._get = lambda path: []                  # no status changes made online
cloud.enabled = lambda: True
cloud.meta_values = lambda root, cfg, store: {"state": {"crawls": [1], "synced_at": 1},
                                              "profile": {"name": "M"}, "skills": {"top": ["Python"]}}
tmp = tempfile.mkdtemp()
store = Store(os.path.join(tmp, "t.db"))
assert store.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
jobs = [{"id": f"j{i}", "company": "Acme", "title": f"SDE {i}", "url": f"https://acme.in/{i}",
         "location": "Pune", "source": "page", "posted_at": None, "description": "d" * 800}
        for i in range(450)]
store.upsert(jobs)

sent.clear()
cloud.sync(tmp, {}, store, ("jobs",), meta=False)                 # a milestone: the rows only
assert sent == [("jobs", 450)], sent                              # one request, not three

sent.clear()
cloud.sync(tmp, {}, store, ("jobs",))                             # the end: nothing new + the facts
assert sent == [("meta", 3)], sent                                # all page facts in one request

sent.clear()
cloud.sync(tmp, {}, store, ("jobs",))                             # nothing changed: nothing sent
assert sent == [], sent

store.db.execute("UPDATE jobs SET score = 8 WHERE id IN ('j1', 'j2')")
store.db.commit()
sent.clear()
cloud.sync(tmp, {}, store, ("jobs",), meta=False)
assert sent == [("jobs", 2)], sent                                # only what changed

# --- sync_soon merges: a milestone and the end asked together send the facts once ----------
calls = []
cloud.sync = lambda root, cfg, store, groups, meta=True: calls.append((groups, meta))
cloud._worker = None
cloud.sync_soon(tmp, lambda: {}, lambda: store, meta=False)
import time
for _ in range(50):
    if cloud._worker is None:
        break
    time.sleep(0.02)
assert calls == [(("jobs",), False)], calls

print("cloud batching tests PASS")
