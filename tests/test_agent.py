"""The crawl agent on canned pages (no network, no browser, no model): the free
readers, the checks that stop a made-up job, and the graph's wiring."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar.agent import extract as ex, graph
from jobradar.agent.browse import View, api_lists


def links(*items):
    return [{"i": i, "tag": "a" if href else "button", "text": text, "href": href}
            for i, (text, href) in enumerate(items)]


# --- the model's reply: one JSON object with a known action, or nothing -------------
assert graph.parse('{"page":"job_list","do":"open","target":3}')["target"] == 3
assert graph.parse('Sure! {"do":"stop","verdict":"no_openings"} hope that helps')["do"] == "stop"
assert graph.parse('{"do":"dance"}') is None
assert graph.parse("no json here") is None

# --- what the model is shown: job links, never the footer or empty icons -----------------
v = View(url="https://acme.in/", links=links(("Careers", "https://acme.in/careers"),
                                              ("Privacy Policy", "https://acme.in/privacy"),
                                              ("", "https://acme.in/"),
                                              ("Follow us", "https://facebook.com/acme"),
                                              ("Products", "https://acme.in/products")))
shown = [l["text"] for l in graph.pick_links(v)]
assert shown == ["Careers", "Products"], shown

# --- a title the page does not show is a title the model made up --------------------------
page = View(url="https://acme.in/careers", text="Open roles: Backend Engineer, Pune. QA Lead.",
            links=links(("Backend Engineer", "https://acme.in/careers/1"), ("QA Lead", "")))
got = ex.from_titles("Acme", page, ["Backend Engineer", "Staff ML Scientist"], "Pune")
assert [j["title"] for j in got] == ["Backend Engineer"]
assert got[0]["location"] == "Pune"
# ...and a place the page does not name is dropped, not believed
assert ex.from_titles("Acme", page, ["QA Lead"], "India")[0]["location"] == ""
# links: the model names numbers, the URLs come from the page
got = ex.from_links("Acme", page, [0, 1, 99], "Pune")
assert [(j["title"], j["url"]) for j in got] == [("Backend Engineer", "https://acme.in/careers/1")]

# --- the checks every result passes ----------------------------------------------------------
kept, why = ex.verify([
    {"title": "Backend Engineer", "url": "https://acme.in/jobs/1"},
    {"title": "Backend Engineer", "url": "https://acme.in/jobs/1"},     # duplicate
    {"title": "Apply now", "url": "https://acme.in/apply"},             # a button, not a job
    {"title": "Java Developer", "url": "https://www.naukri.com/job/9"},  # a portal's listing
])
assert [j["title"] for j in kept] == ["Backend Engineer"] and len(why) == 2, (kept, why)

# --- India counted only where the job names it; the page reader's guess apart ---------------
c = ex.counts([{"title": "SDE", "location": "Bengaluru", "source": "page"},
               {"title": "Sales lead", "location": "India", "source": "page"},     # a guess
               {"title": "Backend Engineer", "location": "India", "source": "agent-text"},
               {"title": "Designer", "location": "Warsaw", "source": "page"}])
assert c == {"jobs": 4, "india": 2, "india_tech": 2, "india_assumed": 1}, c

# --- hosted boards the browser saw, including Oracle behind the company's own domain ---------
v = View(url="https://careers.acme.com/", requests=[
    "https://careers.acme.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?finder=findReqs;siteNumber=CX_1,limit=25"],
    frames=["https://boards.greenhouse.io/embed/job_board?for=acmeco"])
cands = ex.ats_candidates(v)
assert ("greenhouse", "acmeco") in cands and ("oracle", "careers.acme.com/CX_1") in cands, cands

# --- JSON the page loaded: the list of jobs is found however deep it sits ---------------------
lists = api_lists("https://api.acme.in/jobs", "GET", None,
                  {"data": {"meta": {"n": 2}, "openings": [{"jobTitle": "SDE 2", "city": "Pune"},
                                                           {"jobTitle": "QA", "city": "Delhi"}]}})
assert lists and lists[0].path == ["data", "openings"] and len(lists[0].items) == 2
jobs = ex.from_api("Acme", "https://acme.in/careers", lists[0], {"title": "jobTitle", "location": "city"})
assert [(j["title"], j["location"]) for j in jobs] == [("SDE 2", "Pune"), ("QA", "Delhi")]
assert ex.counts(jobs)["india"] == 2

# --- a lapsed domain is dead, not a bot wall ---------------------------------------------------
assert graph._PARKED.search("forsale.godaddy.com") and not graph._PARKED.search("godaddy-careers.acme.com")


# --- the graph, end to end, with a fake tab and a scripted model --------------------------------
class Tab:
    def __init__(self, pages):
        self.pages, self.view, self.opened = pages, View(), []

    def open(self, url):
        self.opened.append(url)
        self.view = self.pages.get(url) or View(url=url, error="HTTPError 404")
        return self.view

    def click(self, i):
        return self.view                   # a button that does nothing


class Model:
    def __init__(self, replies):
        self.replies, self.input_tokens, self.output_tokens, self.seen = list(replies), 0, 0, []

    def chat(self, messages, max_tokens=0):
        self.seen.append(messages[1]["content"])
        self.input_tokens += 500
        self.output_tokens += 50
        return self.replies.pop(0)


class Budget:
    def __init__(self, room):
        self.room, self.spent = room, 0

    def can_afford(self, t):
        return self.room - self.spent >= t

    def record(self, t):
        self.spent += t


POSTING = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",'
           '"title":"Backend Engineer","url":"https://acme.in/jobs/1","datePosted":"2026-12-01",'
           '"jobLocation":{"@type":"Place","address":{"addressLocality":"Pune","addressCountry":"IN"}}}'
           '</script>')
landing = View(url="https://acme.in/careers", title="Careers", text="Join us. See open positions.",
               html="<html><body>Join us</body></html>",
               links=links(("Life at Acme", "https://acme.in/life"), ("Reveal", ""),
                           ("Team page", "https://acme.in/careers/openings")))
openings = View(url="https://acme.in/careers/openings", title="Openings", text="Backend Engineer Pune",
                html=f"<html><head>{POSTING}</head><body>Backend Engineer</body></html>")
company = {"name": "Acme", "url": "https://acme.in/careers", "domain": "acme.in"}

# the model presses a dead button, is told nothing changed, then opens the right link
tab = Tab({"https://acme.in/careers": landing, "https://acme.in/careers/openings": openings})
model = Model(['{"do":"click","target":1}', '{"do":"open","target":2}'])
s = graph.run(tab, model, Budget(100_000), company)
assert s["verdict"] == "found" and s["found_by"] == "agent" and s["method"] == "page", s.get("verdict")
assert [j["title"] for j in s["jobs"]] == ["Backend Engineer"] and s["jobs"][0]["location"] == "Pune, India"
assert "changed nothing" in model.seen[1] and s["steps"] == 2 and s["tokens"] == 1100

# a clear link to the openings is followed by rule: no AI at all
signpost = View(url="https://acme.in/careers", title="Careers", text="Join us.", html="<p>Join us</p>",
                links=links(("Life at Acme", "https://acme.in/life"),
                            ("View open positions", "https://acme.in/careers/openings"),
                            ("Blog", "https://acme.in/blog")))
s = graph.run(Tab({"https://acme.in/careers": signpost, "https://acme.in/careers/openings": openings}),
              Model([]), Budget(0), company)
assert s["verdict"] == "found" and s["found_by"] == "browser" and not s.get("tokens"), s.get("verdict")
assert any(t.startswith("rule: follow 'View open positions'") for t in s["trail"]), s["trail"]

# the rule's choice: list words beat everything, India beats elsewhere, never culture or the same page
here = "https://acme.in/careers"
L = lambda text, href="https://acme.in/x": {"i": 0, "tag": "a", "text": text, "href": href}  # noqa: E731
assert graph.list_link_score(L("See all jobs"), here) >= graph.FOLLOW
assert graph.list_link_score(L("Current openings"), here) >= graph.FOLLOW
assert graph.list_link_score(L("India Job Openings"), here) > graph.list_link_score(L("Job Openings"), here)
assert graph.list_link_score(L("Life at Acme", "https://acme.in/jobs"), here) == 0
assert graph.list_link_score(L("Careers", here), here) == 0
assert graph.list_link_score(L("Careers", "https://acme.in/about"), here) < graph.FOLLOW   # too vague alone
assert graph.list_link_score(L("Careers", "https://acme.in/jobs"), here) < graph.FOLLOW
assert graph.list_link_score({"i": 1, "tag": "button", "text": "View jobs", "href": ""}, here) >= graph.FOLLOW
assert graph.list_link_score({"i": 1, "tag": "button", "text": "Menu", "href": ""}, here) == 0

# with no tokens left the model is never asked, and the company is left for another day
s = graph.run(Tab({"https://acme.in/careers": landing}), Model([]), Budget(0), company)
assert s["verdict"] == "not tried: token budget" and s.get("steps") == 0

# a page the browser reads alone costs nothing
s = graph.run(Tab({"https://acme.in/careers": openings}), Model([]), Budget(0),
              {**company, "url": "https://acme.in/careers"})
assert s["verdict"] == "found" and s["found_by"] == "browser" and not s.get("tokens")

# the start page is gone: the home page is tried before giving up
s = graph.run(Tab({}), Model([]), Budget(0), company)
assert s["verdict"].startswith("unreachable") and "trying the home page" in " ".join(s["trail"])

# the model may stop, with its reason kept
s = graph.run(Tab({"https://acme.in/careers": landing}),
              Model(['{"do":"stop","verdict":"no_openings","note":"says no current openings"}']),
              Budget(100_000), company)
assert s["verdict"] == "agent: no_openings", s["verdict"]

print("agent tests PASS")


# --- the board finder's rules: what is applied to a company, and what only noted ----------
from jobradar.agent import fix
fix.repeatable = lambda name, method, rec, n: ("free: plain reader" if "plain" in rec["url"]
                                               else "browser each scan")
J = [{"title": "SDE 1", "url": "https://acme.in/jobs/1"}]
assert fix.decide("Acme", {"verdict": "dead: domain for sale"})["do"] == "disable"
assert fix.decide("Acme", {"verdict": "blocked: bot check"}) == {"do": "note", "why": "blocked: bot check"}
d = fix.decide("Acme", {"verdict": "found", "jobs": J, "method": "ats",
                        "recipe": {"board": "greenhouse", "slug": "acme"}})
assert (d["do"], d["board"], d["slug"]) == ("board", "greenhouse", "acme")
d = fix.decide("Acme", {"verdict": "found", "jobs": J, "method": "page",
                        "recipe": {"kind": "page", "url": "https://acme.in/plain"}})
assert (d["board"], d["slug"]) == ("page", "https://acme.in/plain")
d = fix.decide("Acme", {"verdict": "found", "jobs": J, "method": "page",
                        "recipe": {"kind": "page", "url": "https://acme.in/js"}})
assert d["board"] == "browser"
# jobs only the AI could pick out are never made a board: the scan would need AI every time
assert fix.decide("Acme", {"verdict": "found", "jobs": J, "method": "links",
                           "recipe": {"kind": "links"}})["do"] == "note"

# applying: the old value is logged, a board another company already reads is not taken twice
import sqlite3
db = sqlite3.connect(":memory:")
db.executescript("CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT, board TEXT, slug TEXT, "
                 "careers_url TEXT, domain TEXT, enabled INTEGER, note TEXT, checked_at REAL);"
                 "CREATE TABLE boards (company TEXT PRIMARY KEY, fetched_at REAL, job_count INTEGER);")
db.execute("INSERT INTO companies VALUES (1,'Acme','page','https://acme.in/careers','','acme.in',1,'',0)")
db.execute("INSERT INTO companies VALUES (2,'Acme Labs','greenhouse','acmelabs','','',1,'',0)")
db.execute("INSERT INTO boards VALUES ('Acme', 1, 0)")
logged = []
fix.apply(db, {"id": 1, "name": "Acme"}, {"do": "board", "board": "greenhouse", "slug": "acme",
                                           "why": "found"}, logged.append)
row = db.execute("SELECT board, slug, careers_url, note FROM companies WHERE id = 1").fetchone()
assert row[:3] == ("greenhouse", "acme", "https://job-boards.greenhouse.io/acme") and "crawl agent" in row[3]
assert logged[0]["old"]["slug"] == "https://acme.in/careers"
assert db.execute("SELECT count(*) FROM boards WHERE company = 'Acme'").fetchone()[0] == 0  # due next scan
fix.apply(db, {"id": 1, "name": "Acme"}, {"do": "board", "board": "greenhouse", "slug": "ACMELABS",
                                           "why": "found"}, logged.append)
assert logged[-1]["do"] == "note" and "already read as 'Acme Labs'" in logged[-1]["why"]

# --- the browser board: a failed render is an error (jobs stay open), not an empty board -----
from jobradar import boards_more, details
import jobradar.details.browser as dbrowser
dbrowser.render = lambda url, timeout=25: ""
try:
    boards_more.browser("Acme", "https://acme.in/careers")
    raise AssertionError("an empty render must raise")
except RuntimeError:
    pass
dbrowser.render = lambda url, timeout=25: f"<html><head>{POSTING}</head></html>"
assert [j["title"] for j in boards_more.browser("Acme", "https://acme.in/careers")] == ["Backend Engineer"]

print("board finder tests PASS")
