"""The hard experience gate on a scan: a NEW posting enters only when its
experience bar was checked and is within max_required_years; an unreadable one
gets a last try in the browser and is held back if still unreadable; every
decision on a new posting lands in logs/experience-gate.log with its evidence.
Jobs already listed keep the old rule (over the bar out, unreadable stays)."""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobradar import details, gatelog
from jobradar import main as m
from jobradar.details.model import Details
from jobradar.store import Store

FILLER = " We build things for customers across India." * 10
base = {"company": "Acme", "location": "Pune", "source": "lever", "posted_at": time.time(), "domain": ""}


def job(i, desc, title="Software Engineer"):
    return dict(base, id=i, title=title, url=f"https://acme.example/jobs/{i}", description=desc)


renders = []


def fake_read(j, report=None, render=False):
    if render:
        renders.append(j["id"])
        if j["id"] == "rescued":            # the browser finds the posting
            return Details(text="Requirements\n• 0-1 years of experience in Node.js\n" + FILLER)
        return Details(error="HTTPError: 403 Forbidden")
    return Details(error="ReadTimeout")


real_read = details.read
details.read = fake_read
try:
    d = Path(tempfile.mkdtemp())
    st = Store(d / "t.db")
    # already listed before today: one unreadable, one a newly caught over-experience
    st.upsert([job("old-thin", "Experience: not stated"),
               job("old-over", "What you will bring:\n• 5 to 7 of years of experience" + FILLER)])
    jobs = [
        job("old-thin", "Experience: not stated"),
        job("old-over", "What you will bring:\n• 5 to 7 of years of experience" + FILLER),
        job("empower", "What you will bring:\n• 5 to 7 of years of experience in software "
                       "development, with a focus on backend or data engineering." + FILLER),
        job("fresher", "Requirements\n• 0-1 years of experience\n• React" + FILLER),
        job("silent", "Requirements\n• Node.js\n• React" + FILLER),     # read, no figure
        job("thin", "Experience: not stated"),                          # never readable
        job("rescued", "Software Engineer"),                            # readable via browser
    ]
    rep = details.Report()
    kept = m.select_jobs(jobs, {"filters": {"max_required_years": 1}}, st, report=rep)
    ids = sorted(j["id"] for j in kept)
    assert ids == ["fresher", "old-thin", "rescued", "silent"], ids
    assert sorted(renders) == ["rescued", "thin"], ("only NEW unreadable postings get the browser", renders)

    log = (d / "logs" / "experience-gate.log").read_text()
    lines = log.splitlines()
    def entry(i):
        hit = [ln for ln in lines if f"/jobs/{i}" in ln]
        assert len(hit) <= 1, hit
        return hit[0] if hit else ""
    assert "REJECT over-experience" in entry("empower") and "asks 5 yrs, limit 1" in entry("empower")
    assert 'requirements: "' in entry("empower") and "5 to 7 of years" in entry("empower"), entry("empower")
    assert "REJECT unverified" in entry("thin") and "403" in entry("thin"), entry("thin")
    assert entry("fresher").split()[2] == "PASS" and "asks 0 yrs" in entry("fresher"), entry("fresher")
    assert "PASS" in entry("silent") and "none stated in a read posting" in entry("silent")
    assert "PASS" in entry("rescued") and "asks 0 yrs" in entry("rescued"), entry("rescued")
    assert entry("old-thin") == "" and entry("old-over") == "", "jobs already listed are not re-logged"
    assert "SCAN" in lines[-1] and "new 5 · entered 3 · over-experience 1 · unverified 1" in lines[-1], lines[-1]
    assert "experience gate: re-read in browser 2 · entered 3 · over-experience 1 · unverified 1" in rep.line(), \
        rep.line()
    assert "|" not in entry("empower").split(" | ")[3], "fields stay one per column"

    # no limit configured: no gate, nothing held back, nothing logged
    d2 = Path(tempfile.mkdtemp())
    kept = m.select_jobs([job("thin2", "Experience: not stated")], {"filters": {}}, Store(d2 / "t.db"))
    assert [j["id"] for j in kept] == ["thin2"] and not (d2 / "logs").exists()
finally:
    details.read = real_read

assert gatelog.path_for(":memory:") is None
print("experience gate PASS")
