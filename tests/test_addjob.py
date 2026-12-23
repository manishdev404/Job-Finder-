"""Add job (addjob.py): what is read out of a page, how a pasted link finds
its job in a board's list, and which listed company a link belongs to.
No network."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar import addjob
from jobradar.store import Store

# --- the link in what was pasted ----------------------------------------------------
assert addjob.link_in("see https://jobs.lever.co/acme/1234abcd). thanks") == "https://jobs.lever.co/acme/1234abcd"
assert addjob.link_in("no link here") == ""

# --- a job title out of a page title ---------------------------------------------------
t = addjob.job_title
assert t("Hevo Data - Associate SDE", "Hevo Data") == "Associate SDE"
assert t("Full Stack Software Engineer - Blue Matter - Careers", "Blue Matter") == "Full Stack Software Engineer"
assert t("Associate Engineer Automation Job Details | kmartau") == "Associate Engineer Automation"
assert t("Software Development Engineer - Full Stack") == "Software Development Engineer - Full Stack"
assert t("Bosch Group UX Designer/ Java developer | SmartRecruiters", "Bosch Group") == "UX Designer/ Java developer"
assert t("Data Engineer", "Data") == "Data Engineer", "a short company name is not cut out of the title"
for page_title in ("Positions - JFrog Career Site", "Check Out Open Positions",
                   "Software Engineer Jobs for Freshers 2026", "Careers"):
    assert t(page_title, "JFrog", "JFrog Career Site") == "", page_title
assert addjob.company_name("JFrog Career Site") == "JFrog" and addjob.company_name("Careers") == ""

# --- the page's own data first, then its tags ----------------------------------------------
ld = ('<script type="application/ld+json">{"@type": "JobPosting", "title": "Gen-AI Engineer", '
      '"hiringOrganization": {"name": "MSIL", "sameAs": "https://careers.marutisuzuki.com"}, '
      '"datePosted": "2026-12-22", "jobLocation": {"address": {"addressLocality": "Gurugram", '
      '"addressCountry": "India"}}}</script><meta property="og:site_name" content="Maruti Suzuki India Limited">')
s = addjob.identify(ld)
assert (s.title, s.company, s.location, s.domain) == (
    "Gen-AI Engineer", "Maruti Suzuki India Limited", "Gurugram, India", "marutisuzuki.com"), s
assert s.posted_at
s = addjob.identify("<meta content=\"Hevo Data's SDE role\" property=\"og:title\"><title>x</title>", "Hevo")
assert s.title == "Hevo Data's SDE role", s

# --- the pasted link's job in the board's list ------------------------------------------------
listed = [
    {"id": "a", "title": "Software Engineer", "url": "https://acme.wd5.myworkdayjobs.com/Ext/job/Pune/Software-Engineer_R39284"},
    {"id": "b", "title": "QA Engineer", "url": "https://jobs.lever.co/acme/8ad7444f-5d60-4fc6-9b77-626acb7ff804"},
    {"id": "c", "title": "Data Engineer", "url": "https://join.acme.com/job/?job=8509030&gh_jid=8509030"},
]
m = addjob.match
assert m(listed, ["https://www.acme.wd5.myworkdayjobs.com/en-US/Ext/job/Pune/Software-Engineer_R39284/?source=LinkedIn"])["id"] == "a"
assert m(listed, ["https://jobs.lever.co/acme/8ad7444f-5d60-4fc6-9b77-626acb7ff804/apply"])["id"] == "b"
assert m(listed, ["https://join.acme.com/job/?gh_jid=8509030&utm_source=x"])["id"] == "c"
assert m(listed, ["https://acme.com/careers/other"], "data engineer")["id"] == "c", "the one job with that title"
assert m(listed, ["https://acme.com/careers/other"]) is None

# --- which listed company a link belongs to ---------------------------------------------------
st = Store(os.path.join(tempfile.mkdtemp(), "t.db"))
st.upsert_company({"name": "Acme", "board": "lever", "slug": "acme", "careers_url": "https://jobs.lever.co/acme"})
st.upsert_company({"name": "CBTS", "board": "page", "slug": "https://ats.rippling.com/cbtsindia/jobs",
                   "careers_url": "https://ats.rippling.com/cbtsindia/jobs"})
st.upsert_company({"name": "Maruti", "board": "phenom", "slug": "https://careers.marutisuzuki.com/in/en",
                   "careers_url": "https://careers.marutisuzuki.com/in/en", "domain": "marutisuzuki.com"})
k = addjob.known_company
assert k(st, "lever", "ACME", "https://jobs.lever.co/acme/x")["name"] == "Acme"
assert k(st, "lever", "other", "https://jobs.lever.co/other/x") is None, "the board's own site is no match"
assert k(st, "other", "", "https://ats.rippling.com/cbtsindia/jobs/123")["name"] == "CBTS"
assert k(st, "other", "", "https://ats.rippling.com/mykaarma/jobs/123") is None, "a shared host, another company"
assert k(st, "other", "", "https://careers.marutisuzuki.com/in/en/job/MSI123")["name"] == "Maruti"
assert k(st, "other", "", "https://www.marutisuzuki.com/jobs/1")["name"] == "Maruti", "the company's site"

print("add job tests PASS")
