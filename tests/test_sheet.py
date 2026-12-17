"""Marking a job "applied", "Add to sheet draft" or "Add to sheet Sapna" also
sends it to the Google Sheet - those three only, once per move; the save
never fails because the sheet did. The row reads like the ones typed by hand:
role with the posting's ID, remark with the fit. The sheet script's own row
logic is tried by tests/sheet_sync_check.js (run at the end, with Node)."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jobradar.sheet as sheet
import jobradar.web.server as srv
from jobradar.store import Store

# --- the posting's reference ID ---------------------------------------------
ref = sheet.job_ref
assert ref("https://barclays.wd3.myworkdayjobs.com/ext/job/Pune/Software-Engineer_JR-0000121951-1") == "JR-0000121951-1"
assert ref("https://paypal.wd1.myworkdayjobs.com/jobs/job/Bangalore/Software-Engineer_R0138600") == "R0138600"
assert ref("https://cisco.wd5.myworkdayjobs.com/C/job/Bangalore-India/Software-Engineer_2027270-1/apply") == "2027270-1"
assert ref("https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/js/job/340730") == "340730"
assert ref("https://toddle.keka.com/careers/jobdetails/70686") == "70686"
assert ref("https://job-boards.greenhouse.io/capco/jobs/8354687") == "", "internal code, not a job ID"
assert ref("https://jobs.lever.co/cin7/510ff0bd-2b01-4645-bf6f-89be209ad154") == ""
assert ref("https://x.com/j", "Location: Bangalore (Hybrid) Job ID: 52921 Profile") == "52921"
assert ref("https://x.com/j", "Req ID: R-11085\nAbout us") == "R-11085"
assert ref("https://x.com/j", "We have 2000 jobs and reference checks") == ""

# --- city and work mode -------------------------------------------------------
assert sheet._place("India - Bengaluru", "hybrid") == "Bengaluru Hybrid"
assert sheet._place("Pune, Gera Commerzone SEZ", "") == "Pune"
assert sheet._place("Bangalore, Karnataka, India", "onsite") == "Bangalore WFO"
assert sheet._place("Remote", "remote") == "Remote"
assert sheet._place("India", "") == "India", "no city named: the country beats nothing"

# --- the whole row ------------------------------------------------------------
mine = ["JavaScript", "React", "Node.js", "Java", "Spring Boot", "AWS"]
row = sheet.entry(
    {"company": "Acme", "title": "Software Engineer", "location": "India - Bengaluru", "notes": "",
     "url": "https://acme.wd3.myworkdayjobs.com/x/job/Blr/Software-Engineer_R11085",
     "applied_at": 1794772500.0, "skills": ""},
    {"breakdown": '{"skills": 88}', "score": 9, "years_min": 1, "years_max": 3,
     "skills": "Python, JavaScript, React, Node.js, Docker, AWS", "work_mode": "hybrid"},
    mine)
assert row["title"] == "Software Engineer  ID: R11085", row
assert row["notes"] == "ATS 88% | 1-3 yrs | JS+React+Node+AWS | Bengaluru Hybrid", row
assert row["date"] == "2026-11-16", row      # local date of applied_at (IST machine)
assert row["status"] == "B Application Submitted" and "over" not in row, row
bare = sheet.entry({"company": "Beta", "title": "Dev", "url": "b", "notes": "via referral"}, None, mine)
assert bare["title"] == "Dev" and bare["notes"] == "via referral" and bare["date"] == "", bare

# a draft: the sheet's own status text, and what it may replace there
for status, text in [("sheet_draft", "H Draft"), ("sheet_sapna", "Sapna need to apply")]:
    d = sheet.entry({"company": "Beta", "title": "Dev", "url": "b", "status": status}, None, mine)
    assert d["status"] == text and d["date"] == "", d
    assert d["over"] == ["", "H Draft", "Sapna need to apply"], d

# --- when it is sent ------------------------------------------------------------
tmp = Path(tempfile.mkdtemp()) / "t.db"
srv.store = lambda: Store(tmp)
srv.cfg = lambda: {"skills": {"top": mine}}
Store(tmp).upsert([{"id": "j1", "company": "Acme", "title": "SDE 1", "url": "https://acme.com/jobs/1",
                    "location": "Bengaluru", "posted_at": None, "source": "greenhouse",
                    "description": "", "domain": "acme.com"}])

sent = []
real_record, real_enabled = sheet.record, sheet.enabled
sheet.enabled = lambda: True
sheet.record = lambda r: sent.append(r) or "added to Google Sheet"

# any other status: nothing goes to the sheet
out = srv.job_status("j1", srv.StatusIn(status="referral_asked"))
assert out["sheet"] == "" and sent == [], (out, sent)

# draft, then Sapna's, then applied: one Job Radar application, each move sent
for status in ("sheet_draft", "sheet_sapna", "applied"):
    out = srv.job_status("j1", srv.StatusIn(status=status))
    assert out["sheet"] == "added to Google Sheet", (status, out)
assert [(r["company"], r["title"], r["url"]) for r in sent] == [("Acme", "SDE 1", "https://acme.com/jobs/1")] * 3, sent
assert [r["status"] for r in sent] == ["H Draft", "Sapna need to apply", "B Application Submitted"], sent
assert not sent[0]["date"] and sent[2]["date"], "a draft has no applied date; applied does"
assert len(Store(tmp).applications()) == 1, "one history entry for the job"
ev = [e["status"] for e in Store(tmp).events(out["id"])]
assert ev == ["referral_asked", "sheet_draft", "sheet_sapna", "applied"], ev

# the same status again, or a later stage: nothing more
srv.job_status("j1", srv.StatusIn(status="applied"))
srv.update_application(out["id"], srv.StatusIn(status="interview"))
srv.update_application(out["id"], srv.StatusIn(status="interview", notes="round 1 done"))
assert len(sent) == 3, sent

# the History page's dropdown and "add" form send too
srv.update_application(out["id"], srv.StatusIn(status="applied"))
srv.add_application(srv.ApplicationIn(company="Beta", title="Dev", url="b", status="applied"))
srv.add_application(srv.ApplicationIn(company="Gamma", title="Dev", url="g", status="not_applied"))
srv.add_application(srv.ApplicationIn(company="Delta", title="Dev", url="d", status="sheet_sapna"))
assert [r["company"] for r in sent[3:]] == ["Acme", "Beta", "Delta"], sent
assert Store(tmp).db.execute("SELECT applied_at FROM applications WHERE company = 'Delta'"
                             ).fetchone()[0] is None, "a draft is not an application yet"

# what the page is told, from the script's answer
sheet.record, sheet.enabled = real_record, real_enabled
real_post = sheet._post
os.environ["JOBRADAR_SHEET_URL"], os.environ["JOBRADAR_SHEET_TOKEN"] = "http://x/exec", "t"
draft = sheet.entry({"company": "A", "status": "sheet_draft"}, None, [])
for answer, said in [({"action": "added"}, "added to Google Sheet as H Draft"),
                     ({"action": "updated", "was": "Sapna need to apply"},
                      "Google Sheet: Sapna need to apply → H Draft"),
                     ({"action": "already", "was": "H Draft"}, "already in Google Sheet as H Draft"),
                     ({"action": "kept", "was": "B Application Submitted"},
                      "Google Sheet kept at B Application Submitted, not moved back to H Draft")]:
    sheet._script_ok = True
    sheet._post = lambda p, a=answer: a
    assert sheet.record(draft) == said, (answer, sheet.record(draft))

# an old script (no version) would file a draft as applied: not sent to it
posted = []
sheet._script_ok = False
sheet._post = lambda p: posted.append(p) or {"ok": True, "tab": "t", "rows": 5}
assert sheet.record(draft).startswith("Google Sheet not updated: its script is the old one")
assert posted == [{"ping": True}], posted
assert sheet.record(sheet.entry({"company": "A"}, None, [])) == "sent to Google Sheet", \
    "applied still goes to an old script"
sheet._post, sheet._script_ok = real_post, False

# no .env settings: nothing sent; a broken sheet never raises
os.environ.pop("JOBRADAR_SHEET_URL", None)
assert sheet.record({"company": "A"}) == ""
os.environ["JOBRADAR_SHEET_URL"] = "http://127.0.0.1:9/exec"   # nothing listens there
os.environ["JOBRADAR_SHEET_TOKEN"] = "t"
assert sheet.record({"company": "A"}).startswith("Google Sheet not updated"), "must not raise"
assert sheet.record(draft).startswith("Google Sheet not updated"), "nor for a draft"
print("sheet tests PASS", flush=True)

# --- the sheet script's row logic (docs/sheet-sync.gs), with Node -------------------
check = Path(__file__).with_name("sheet_sync_check.js")
if shutil.which("node"):
    subprocess.run(["node", str(check)], check=True)
else:
    print("sheet script tests SKIPPED: Node.js is not installed")
