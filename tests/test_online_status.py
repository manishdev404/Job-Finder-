"""A status set on the online copy (Applied, Add to sheet draft, Add to sheet
Sapna) waits in Supabase's status_changes until the laptop's next sync takes
it into jobradar.db - dated when it was set, never over a newer change made
on the laptop, and marked taken only once the push carrying it went through.
No network: every request is answered or recorded here."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar import cloud
from jobradar.store import Store

tmp = tempfile.mkdtemp()
store = Store(os.path.join(tmp, "t.db"))
store.upsert([{"id": f"j{i}", "company": "Acme", "title": f"SDE {i}", "url": f"https://acme.in/{i}",
               "location": "Pune", "source": "page", "posted_at": None, "description": ""}
              for i in range(1, 5)])
T = 1_790_000_000.0          # when the changes were made online, before this test runs


def status(job_id):
    row = store.application_for(job_id)
    return row["status"] if row else None


def events(app_id):
    return [(e["status"], e["at"]) for e in store.events(app_id)]


# --- taking changes -------------------------------------------------------------------------
# a job with no history yet: its application starts with the online status, dated then
n = cloud.take_online(store, [{"id": 1, "job_id": "j1", "app_id": None, "status": "sheet_draft", "at": T}])
assert n == 1 and status("j1") == "sheet_draft"
a1 = store.application_for("j1")
assert a1["updated_at"] == T and a1["applied_at"] is None and events(a1["id"]) == [("sheet_draft", T)]

# draft -> Sapna's -> applied, made online in that order: applied is dated when it was set
n = cloud.take_online(store, [
    {"id": 2, "job_id": "j1", "app_id": None, "status": "sheet_sapna", "at": T + 60},
    {"id": 3, "job_id": "j1", "app_id": None, "status": "applied", "at": T + 120},
])
assert n == 2 and status("j1") == "applied"
assert store.application_for("j1")["applied_at"] == T + 120
assert [s for s, _ in events(a1["id"])] == ["sheet_draft", "sheet_sapna", "applied"]
assert len(store.applications()) == 1, "one application for the job"

# taken again (the mark failed last time): nothing changes
again = [{"id": 3, "job_id": "j1", "app_id": None, "status": "applied", "at": T + 120}]
assert cloud.take_online(store, again) == 0 and len(events(a1["id"])) == 3

# the laptop moved the job on after the online change: the newer one wins
store.set_job_status("j2", "interview")                 # now, after T
assert cloud.take_online(store, [{"id": 4, "job_id": "j2", "app_id": None,
                                  "status": "sheet_draft", "at": T}]) == 0
assert status("j2") == "interview"

# ...but a note typed since is not a status change: the online status still comes in
store.set_job_status("j3", "referral_asked", at=T)
store.update_application(store.application_for("j3")["id"], notes="pinged Ravi")
assert cloud.take_online(store, [{"id": 5, "job_id": "j3", "app_id": None,
                                  "status": "sheet_sapna", "at": T + 30}]) == 1
assert status("j3") == "sheet_sapna" and store.application_for("j3")["notes"] == "pinged Ravi"

# a History row added by hand (no job): found by its application id
hand = store.add_application("Beta", "Dev", "https://beta.in/1", status="sheet_draft", at=T)
assert cloud.take_online(store, [{"id": 6, "job_id": None, "app_id": hand,
                                  "status": "applied", "at": T + 10}]) == 1
assert store.db.execute("SELECT status FROM applications WHERE id = ?", (hand,)).fetchone()[0] == "applied"

# passed over: a status the online copy may not set, a job or application gone, no time
skip = [{"id": 7, "job_id": "j4", "app_id": None, "status": "interview", "at": T},
        {"id": 8, "job_id": "gone", "app_id": None, "status": "applied", "at": T},
        {"id": 9, "job_id": None, "app_id": 99999, "status": "applied", "at": T},
        {"id": 10, "job_id": "j4", "app_id": None, "status": "applied", "at": None}]
assert cloud.take_online(store, skip) == 0 and status("j4") is None

# --- in a sync: taken first, pushed, then marked taken ----------------------------------------
calls = []
inbox = [{"id": 11, "job_id": "j4", "app_id": None, "status": "sheet_sapna", "at": T}]
cloud.enabled = lambda: True
cloud._get = lambda path: calls.append(("get", path.split("?")[0])) or list(inbox)
cloud._upsert = lambda table, rows, key: calls.append(("push", table, len(rows)))
cloud._delete = lambda table, key, keys: calls.append(("delete", table))
cloud._call = lambda method, path, body=None, prefer="": calls.append((method, path, body))
cloud.meta_values = lambda root, cfg, store: {}

got = cloud.sync(tmp, {}, store, ("jobs",))
assert got["online"] == 1 and status("j4") == "sheet_sapna", got
assert calls[0] == ("get", "status_changes"), calls
pushed = [c for c in calls if c[0] == "push"]
assert ("push", "applications", 5) in pushed, pushed       # the taken status goes up with them
mark = calls[-1]
assert mark[0] == "PATCH" and mark[1] == "status_changes?id=in.(11)" and mark[2]["taken_at"], calls
assert calls.index(mark) > max(calls.index(p) for p in pushed), "marked after the push"

# the push fails: nothing is marked, so the next sync takes them again (and changes nothing)
calls.clear()
inbox = [{"id": 12, "job_id": "j2", "app_id": None, "status": "applied", "at": T + 10**6}]


def down(table, rows, key):
    raise cloud.CloudError("Supabase unreachable: ConnectionError")


real_upsert, cloud._upsert = cloud._upsert, down
store.update_application(store.application_for("j2")["id"], notes="x")   # something to push
try:
    cloud.sync(tmp, {}, store, ("jobs",))
    raise AssertionError("the failed push should raise")
except cloud.CloudError:
    pass
assert not [c for c in calls if c[0] == "PATCH"], calls
cloud._upsert = real_upsert
assert cloud.take_online(store, inbox) == 0, "already taken into jobradar.db"

# companies only: the inbox is not read
calls.clear()
cloud.sync(tmp, {}, store, ("companies",))
assert ("get", "status_changes") not in calls, calls

# Supabase without the table yet (schema.sql not run again): the sync goes on without it
cloud._get = lambda path: None
assert "online" not in cloud.sync(tmp, {}, store, ("jobs",))

print("online status tests PASS", flush=True)

# --- the online copy's code (web/lib/server/sheet.ts, pending.ts), with Node ----------------
# sheet.ts must build the row sheet.py builds: these cases, with sheet.py's answers.
import json, shutil, subprocess
from pathlib import Path
from jobradar import sheet

MINE = ["JavaScript", "React", "Node.js", "Java", "Spring Boot", "AWS"]
CASES = [
    ({"company": "Acme", "title": "Software Engineer", "location": "India - Bengaluru", "notes": "",
      "url": "https://acme.wd3.myworkdayjobs.com/x/job/Blr/Software-Engineer_R11085",
      "applied_at": 1794772500.0, "skills": "", "status": "applied"},
     {"breakdown": '{"skills": 88}', "score": 9, "years_min": 1, "years_max": 3,
      "skills": "Python, JavaScript, React, Node.js, Docker, AWS", "work_mode": "hybrid"}),
    ({"company": "Beta", "title": "Dev", "url": "https://beta.in/1", "status": "sheet_draft",
      "location": "Pune, Gera Commerzone SEZ"},
     {"score": 7, "years_min": 0, "skills": "Go, Rust, Kafka", "work_mode": "",
      "description": "Location: Pune. Job ID: 52921 Profile"}),
    ({"company": "Gamma", "title": "SDE", "url": "g", "notes": "via referral", "status": "sheet_sapna",
      "location": "Bangalore, Karnataka, India", "experience": "2+ yrs"},
     {"work_mode": "onsite", "experience": "not stated", "skills": "Java, Spring Boot"}),
    ({"company": "Delta", "title": "Engineer", "url": "https://eeho.fa.us2.oraclecloud.com/x/job/340730",
      "status": "applied", "location": "Remote", "applied_at": None}, None),
]
cases = [{"app": app, "job": job, "mine": MINE, "status": app["status"],
          "want": sheet.entry(app, job, MINE)} for app, job in CASES]
assert cases[1]["want"]["over"] and "over" not in cases[0]["want"]
check = Path(__file__).with_name("online_check.js")
if shutil.which("node") and (Path(__file__).parent.parent / "web/node_modules/typescript").exists():
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(cases, f)
    subprocess.run(["node", str(check), f.name], check=True)
else:
    print("online copy tests SKIPPED: needs Node.js and web/node_modules (cd web && npm ci)")
