"""Two dates per job: posted_at (when the job site says it went up) and
first_seen (when Job Radar saved it). A job the site gives no date for counts
as posted the day it was found; jobs saved before that rule took their added
date once. The page's date range, and what a Scan scores, use one or the other."""
import json, os, sqlite3, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobradar.store import Store

DAY = 86400


def job(i, posted=None, company="Acme"):
    return {"id": i, "company": company, "title": f"Engineer {i}", "url": "u", "location": "Remote",
            "posted_at": posted, "source": "greenhouse", "description": "python react", "domain": ""}


def row(st, i):
    return st.db.execute("SELECT posted_at, first_seen FROM jobs WHERE id = ?", (i,)).fetchone()


# --- saving ---------------------------------------------------------------------
path = Path(tempfile.mkdtemp()) / "t.db"
st = Store(path)
assert st.db.execute("PRAGMA user_version").fetchone()[0] == 1, "a new database starts on the rule"
old = time.time() - 20 * DAY
st.upsert([job("undated"), job("dated", posted=old)])
r = row(st, "undated")
assert r["posted_at"] == r["first_seen"], "no date from the site: posted the day it was found"
r = row(st, "dated")
assert r["posted_at"] == old and r["first_seen"] > old, "the site's own date is kept"
st.upsert([job("dated", posted=None)])
assert row(st, "dated")["posted_at"] == old, "seeing it again changes neither date"
st.db.execute("UPDATE jobs SET posted_at = NULL WHERE id = 'undated'")   # saved by older code
st.upsert([job("undated")])
r = row(st, "undated")
assert r["posted_at"] == r["first_seen"], "seen again without a date: gets its added date"

# a re-read posting that names no date keeps the saved one; one that does, wins
st.save_facts({"id": "dated", "description": "x", "posted_at": None})
assert row(st, "dated")["posted_at"] == old
st.save_facts({"id": "dated", "description": "x", "posted_at": old - DAY})
assert row(st, "dated")["posted_at"] == old - DAY
print("saving both dates PASS")

# --- jobs saved before the rule: posting date = added date, once -----------------
st.db.execute("UPDATE jobs SET posted_at = NULL WHERE id = 'undated'")
st.db.execute("PRAGMA user_version = 0")
st.db.commit()
st.db.close()
st = Store(path)
for i in ("undated", "dated"):
    r = row(st, i)
    assert r["posted_at"] == r["first_seen"], f"{i}: an old job's posting date is its added date"
assert st.db.execute("PRAGMA user_version").fetchone()[0] == 1
st.db.execute("UPDATE jobs SET posted_at = ? WHERE id = 'dated'", (old,))
st.db.commit()
st.db.close()
assert row(Store(path), "dated")["posted_at"] == old, "only once: a later real date stays"
print("old jobs, once PASS")

# --- the Scan's range: posted or added --------------------------------------------
import jobradar.web.server as srv

srv.sources.fetch_company = lambda entry: ([job("fresh"), job("week-old", posted=time.time() - 7 * DAY)],
                                           None)
srv.sources.discover = lambda q, n: ([], [])
srv.get_profile = lambda c, scorer: "profile"
srv.cfg = lambda: {
    "companies": [{"name": "Acme", "board": "greenhouse", "slug": "acme"}],
    "discovery": {"enabled": False},
    "filters": {},
    "llm": {"provider": "fake", "batch_size": 5},
    "resume_path": "resume.example.txt",
}


class Scorer:
    def __init__(self):
        self.seen = []

    def score_batch(self, prof, jobs):
        self.seen += [j["id"] for j in jobs]
        return {j["id"]: (7, "fits", {"skills": 80}) for j in jobs}


def scan(by):
    tmp = Path(tempfile.mkdtemp()) / "t.db"
    srv.store = lambda: Store(tmp)
    scorer = Scorer()
    srv.get_scorer = lambda c: scorer
    for chunk in srv._scan_events(limit=100, days=3, by=by):
        for line in chunk.splitlines():
            if line.startswith("data: "):
                d = json.loads(line[6:])
                assert d["type"] != "error", d
    saved = {r["id"] for r in Store(tmp).db.execute("SELECT id FROM jobs")}
    return saved, sorted(scorer.seen)


saved, scored = scan("posted")
assert saved == {"fresh"}, f"posted in the last 3 days: a week-old posting is not saved: {saved}"
assert scored == ["fresh"], scored
saved, scored = scan("added")
assert saved == {"fresh", "week-old"}, f"added in the last 3 days: both were found now: {saved}"
assert scored == ["fresh", "week-old"], scored
assert srv._state["by"] == "added" and srv._state["scanning"] is False
print("scan range by posted / added PASS")
