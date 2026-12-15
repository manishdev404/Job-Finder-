"""The crawl agent as a LangGraph graph.

    START -> go -> read --found--> END
                    |
                    v
                  think --open/click--> go
                    |
                    +--jobs/api--> extract --passed--> END
                    |                 |
                    |                 +--failed checks--> think
                    +--stop / out of steps or tokens--> END

`go` and `read` cost nothing: a browser and the free readers. Only `think`
calls the model, at most `max_steps` times per company, and every call is
checked against the daily token budget first and recorded after.
"""
from __future__ import annotations

import json
import re
from typing import TypedDict
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph

from ..boards_more import _ATS_HOST
from ..llm import RateLimited
from . import extract as ex
from .browse import Tab, View

SYSTEM = """You navigate a company's website for a job crawler. You see one page as numbered links and buttons, the start of its text, and any JSON lists the page loaded. Goal: reach this company's list of open jobs and say which items are jobs.

Reply with ONE JSON object and nothing else:
{"page": "job_list|careers_landing|job_detail|not_careers|no_openings|blocked|error", "do": "...", ...}

do=open   {"target": N}  follow link N: open positions, "view all jobs", "current openings", "join us", or a hiring system (Greenhouse, Lever, Workday, Keka, Darwinbox, Zoho Recruit, SmartRecruiters...)
do=click  {"target": N}  press button N when it reveals jobs ("See openings", "Load more", a Jobs tab)
do=jobs   {"links": [N, ...]}  the page lists jobs as links: give the number of every link that is ONE job posting (a role title). Not departments, filters, locations or "apply" buttons.
          or {"titles": ["exact title as shown", ...]} when the jobs are listed without their own links
          optional "location": "<place>" when the page gives one place for all of them
do=api    {"target": N, "title": "<key>", "url": "<key or null>", "location": "<key or null>"}  JSON list (AN) holds the jobs; keys may be dotted (location.city)
do=stop   {"verdict": "no_openings|not_careers|blocked|dead|unclear", "note": "<max 12 words>"}

Rules: the user wants jobs in India - when a site splits openings by country, prefer India. Never invent numbers or titles. At most 40 jobs. Prefer do=api when a JSON list clearly holds the jobs. Use no_openings when the site says there are none, or only asks for a CV by email. Do not open job portals (Naukri, LinkedIn, Indeed) - they are not the employer."""

_JOBWORD = re.compile(r"career|job|opening|position|vacanc|join|hiring|work with|apply|role|opportunit|"
                      r"talent|recruit|requisition", re.I)
_JUNK = re.compile(r"privacy|terms|cookie|log ?in|sign ?in|sign ?up|facebook|twitter|instagram|youtube|"
                   r"linkedin\.com/(company|in)/|whatsapp|mailto:|tel:|javascript:|/blog|/press|/news|"
                   r"investor", re.I)
_HINT = re.compile(r"open (positions|roles)|current openings|no (open|current)|vacanc|we.?re hiring|"
                   r"join (us|our team)|job openings", re.I)
_BOT_WALL = re.compile(r"captcha|are you a (human|robot)|person or a robot|verify (that )?you are (a )?human|"
                       r"attention required|just a moment\.\.\.|checking your browser|access denied|"
                       r"request unsuccessful\. incapsula", re.I)
# A domain that lapsed: the registrar or a broker shows a sale page, and some
# of those answer automated visits with "Access Denied" besides.
_PARKED = re.compile(r"(^|\.)(forsale\.godaddy\.com|sedo\.com|dan\.com|hugedomains\.com|afternic\.com|"
                     r"parkingcrew\.net|bodis\.com|undeveloped\.com|domainmarket\.com)$", re.I)
MAX_LINKS = 60
FREE_HOPS = 2

# --- the free hop: what the AI did on most landing pages, as a crawler rule ---
# A careers landing page ("Join us! [View open positions]") holds no jobs; the
# link to the list does. Scored by its words and address; followed without
# asking the AI when it scores FOLLOW or more.
_TO_LIST = re.compile(r"\b(?:(?:view|see|browse|search|explore|find|show|check)\s+(?:all\s+|our\s+)?"
                      r"(?:current\s+|open\s+|latest\s+|available\s+)?(?:jobs?|openings?|positions?|roles?|"
                      r"vacanc(?:y|ies)|opportunit(?:y|ies)|careers?)|(?:open|current|job|available)\s+"
                      r"(?:positions?|roles?|openings?|vacanc(?:y|ies)|opportunit(?:y|ies))|all\s+jobs|"
                      r"job\s+search|search\s+jobs|job\s+board)\b", re.I)
_TO_LIST_WEAK = re.compile(r"\b(we.?re hiring|join (?:us|our team)|apply now|careers? (?:portal|site|page)|"
                           r"work with us|explore careers|jobs|openings|careers)\b", re.I)
_LIST_PATH = re.compile(r"/(?:jobs?|openings?|positions?|vacanc|job-?search|search-?jobs|opportunit|"
                        r"requisitions?|job-?openings|current-?openings|open-?positions)(?=[/?#._-]|$)", re.I)
_NOT_LIST = re.compile(r"\b(life at|culture|benefits|perks|values|blog|news|press|stories|faq|"
                       r"hiring process|how we hire|internship program|alumni|events?)\b", re.I)
FOLLOW = 5


def list_link_score(l: dict, here: str) -> int:
    text, href = l["text"] or "", l["href"] or ""
    if _JUNK.search(f"{text} {href}") or _NOT_LIST.search(text) or len(text) > 60:
        return 0
    if href and href.split("#")[0].rstrip("/") == here.split("#")[0].rstrip("/"):
        return 0
    score = 0
    if _TO_LIST.search(text):
        score += 5
    elif _TO_LIST_WEAK.search(text):
        score += 2
    if href and _LIST_PATH.search(urlparse(href).path):
        score += 2
    if re.search(r"\bindia\b", text, re.I):
        score += 2              # "India Job Openings" over "Job Openings": you work in India
    if not href and score < 5:
        return 0                # a button is pressed only on clear words
    return score


def free_link(v: View, visited: list) -> dict | None:
    """The link (or button) most likely to lead to the list of openings, if
    one is clear enough to follow without asking the AI."""
    seen = {u.split("#")[0].rstrip("/") for u in visited}
    best, top = None, 0
    for l in v.links:
        if l["href"] and l["href"].split("#")[0].rstrip("/") in seen:
            continue
        sc = list_link_score(l, v.url)
        if sc > top:
            best, top = l, sc
    return best if top >= FOLLOW else None


class S(TypedDict, total=False):
    name: str
    domain: str
    goto: dict          # {"open": url} or {"click": n}
    next: str
    steps: int          # model calls
    hops: int           # pages opened or buttons pressed
    trail: list
    feedback: str
    decision: dict
    jobs: list
    method: str         # ats | page | api | links | text
    recipe: dict
    found_by: str       # browser (no model) | agent (model helped)
    verdict: str
    tokens: int
    calls: list
    free_hops: int      # links followed by rule, no AI
    visited: list


def _short(href: str, host: str) -> str:
    u = urlparse(href)
    if u.netloc == host:
        return (u.path + ("?" + u.query if u.query else ""))[:70] or "/"
    return (u.netloc + u.path)[:80]


def pick_links(v: View) -> list[dict]:
    """The links worth showing: anything about jobs or a hiring system first,
    then the rest in page order, never the footer's privacy and social links."""
    good, rest = [], []
    for l in v.links:
        hay = f"{l['text']} {l['href']}"
        if _JUNK.search(hay) or not l["text"]:
            continue
        if _JOBWORD.search(hay) or _ATS_HOST.search(urlparse(l["href"]).netloc):
            good.append(l)
        else:
            rest.append(l)
    keep = {l["i"] for l in (good + rest)[:MAX_LINKS]}
    return [l for l in v.links if l["i"] in keep]


def snippet(text: str) -> str:
    head = text[:350]
    m = _HINT.search(text, 350)
    if m:
        head += " ... " + text[max(350, m.start() - 150):m.start() + 300]
    return head


def observe(s: S, v: View) -> str:
    host = urlparse(v.url).netloc
    lines = [f"Company: {s['name']} ({s.get('domain') or '?'})", f"Page: {v.url}",
             f"Title: {v.title[:100]}"]
    if s.get("trail"):
        lines.append("So far: " + " | ".join(s["trail"][-4:]))
    if s.get("feedback"):
        lines.append("Note: " + s["feedback"])
    lines.append("Text: " + snippet(v.text))
    lines.append("Links and buttons:")
    for l in pick_links(v):
        where = f" -> {_short(l['href'], host)}" if l["href"] else ""
        lines.append(f"[{l['i']}] {l['tag']} \"{l['text'][:70]}\"{where}")
    if v.apis:
        lines.append("JSON lists the page loaded:")
        lines += [a.describe(n) for n, a in enumerate(v.apis[:4])]
    return "\n".join(lines)


def parse(reply: str) -> dict | None:
    m = re.search(r"\{.*\}", reply or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return d if isinstance(d, dict) and d.get("do") in ("open", "click", "jobs", "api", "stop") else None


def build(tab: Tab, llm, budget, max_steps: int = 4, max_hops: int = 5, per_call: int = 2600):
    """A compiled graph for one company's tab. The tab, model and budget live
    here, not in the state: the state stays plain data a checkpointer can keep."""
    box: dict = {"v": View()}

    def go(s: S) -> dict:
        g = s["goto"]
        trail = list(s.get("trail") or [])
        before = (box["v"].url, box["v"].text[:4000])
        if "click" in g:
            label = next((l["text"] for l in box["v"].links if l["i"] == g["click"]), "?")
            v = tab.click(g["click"])
            trail.append(f"clicked '{label[:40]}'")
            if not v.error and (v.url, v.text[:4000]) == before:
                box["v"] = v
                return {"hops": s.get("hops", 0) + 1, "trail": trail, "next": "think",
                        "feedback": f"pressing '{label[:40]}' changed nothing; choose something else"}
        else:
            v = tab.open(g["open"])
            trail.append(f"opened {_short(g['open'], urlparse(box['v'].url).netloc)}")
            if v.error and not s.get("hops") and s.get("domain"):
                home = f"https://{s['domain']}/"
                if g["open"].rstrip("/") != home.rstrip("/"):
                    trail.append(f"start page failed ({v.error[:50]}), trying the home page")
                    v = tab.open(home)
        box["v"] = v
        out = {"hops": s.get("hops", 0) + 1, "trail": trail, "feedback": "",
               "visited": list(s.get("visited") or []) + [g.get("open") or "", v.url]}
        if v.error and "click" not in g:
            return {**out, "next": "end", "verdict": f"unreachable: {v.error[:80]}"}
        if v.error:
            return {**out, "next": "think", "feedback": f"that did not work ({v.error})"}
        return {**out, "next": "read"}

    def read(s: S) -> dict:
        v = box["v"]
        who = "agent" if s.get("steps") else "browser"
        if _PARKED.search(urlparse(v.url).hostname or ""):
            return {"next": "end", "verdict": "dead: domain for sale"}
        if "captcha" in v.url.lower() or _BOT_WALL.search(f"{v.title} {v.text[:600]}"):
            return {"next": "end", "verdict": "blocked: bot check"}
        best = ex.try_ats(s["name"], ex.ats_candidates(v))
        if best and best["jobs"]:
            return {"next": "end", "verdict": "found", "jobs": best["jobs"], "method": "ats",
                    "found_by": who, "recipe": {"board": best["board"], "slug": best["slug"]}}
        jobs, _ = ex.verify(ex.rendered_page(s["name"], v))
        if jobs:
            return {"next": "end", "verdict": "found", "jobs": jobs, "method": "page",
                    "found_by": who, "recipe": {"kind": "page", "url": v.url}}
        if best:
            return {"next": "end", "verdict": "board found, no openings now", "jobs": [],
                    "method": "ats", "found_by": who,
                    "recipe": {"board": best["board"], "slug": best["slug"]}}
        trail = list(s.get("trail") or []) + ["free readers found nothing here"]
        if s.get("free_hops", 0) < FREE_HOPS and s.get("hops", 0) < max_hops:
            link = free_link(v, s.get("visited") or [v.url])
            if link:
                trail.append(f"rule: follow '{link['text'][:40]}'")
                goto = {"open": link["href"]} if link["href"] else {"click": link["i"]}
                return {"next": "go", "goto": goto, "trail": trail,
                        "free_hops": s.get("free_hops", 0) + 1}
        return {"next": "think", "trail": trail}

    def think(s: S) -> dict:
        steps = s.get("steps", 0)
        if steps >= max_steps:
            return {"next": "end", "verdict": "gave up: step limit"}
        if not budget.can_afford(per_call):
            return {"next": "end",
                    "verdict": "not tried: token budget" if not steps else "stopped: token budget"}
        v = box["v"]
        user = observe(s, v)
        before = llm.input_tokens + llm.output_tokens
        try:
            reply = llm.chat([{"role": "system", "content": SYSTEM},
                              {"role": "user", "content": user}], max_tokens=1400)
        except RateLimited:
            return {"next": "end", "verdict": "stopped: rate limited"}
        except Exception as e:  # noqa: BLE001 - a failed call ends this company, not the run
            return {"next": "end", "verdict": f"model error: {str(e)[:80]}"}
        used = llm.input_tokens + llm.output_tokens - before
        budget.record(used)
        calls = list(s.get("calls") or []) + [{"user": user, "reply": reply, "tokens": used}]
        out = {"steps": steps + 1, "tokens": s.get("tokens", 0) + used, "calls": calls,
               "feedback": ""}
        d = parse(reply)
        if d is None:
            return {**out, "next": "think", "feedback": "your last reply was not one valid JSON object"}
        out["decision"] = d
        by_i = {l["i"]: l for l in v.links}
        if d["do"] in ("open", "click"):
            if s.get("hops", 0) >= max_hops:
                return {**out, "next": "end", "verdict": "gave up: page limit"}
            link = by_i.get(d.get("target"))
            if link is None:
                return {**out, "next": "think", "feedback": f"there is no item {d.get('target')}"}
            if d["do"] == "open" and link["href"]:
                if link["href"].split("#")[0] == v.url.split("#")[0]:
                    return {**out, "next": "think", "feedback": "that link is this same page"}
                return {**out, "next": "go", "goto": {"open": link["href"]}}
            return {**out, "next": "go", "goto": {"click": link["i"]}}
        if d["do"] in ("jobs", "api"):
            return {**out, "next": "extract"}
        return {**out, "next": "end", "verdict": f"agent: {d.get('verdict', 'unclear')}",
                "trail": list(s.get("trail") or []) + [f"stopped: {str(d.get('note', ''))[:60]}"]}

    def extract(s: S) -> dict:
        v, d = box["v"], s["decision"]
        where = str(d.get("location") or "")
        if d["do"] == "api":
            try:
                api = v.apis[int(d.get("target"))]
            except (TypeError, ValueError, IndexError):
                return {"next": "think", "feedback": "there is no such JSON list"}
            fields = {k: d.get(k) for k in ("title", "url", "location", "posted") if d.get(k)}
            jobs, method = ex.from_api(s["name"], v.url, api, fields), "api"
            recipe = {"kind": "api", "url": api.url, "method": api.method, "body": api.body,
                      "path": api.path, "fields": fields}
        elif d.get("links"):
            jobs, method = ex.from_links(s["name"], v, d["links"], where), "links"
            recipe = {"kind": "links", "url": v.url}
        else:
            jobs, method = ex.from_titles(s["name"], v, d.get("titles") or [], where), "text"
            recipe = {"kind": "text", "url": v.url}
        kept, why = ex.verify(jobs)
        if kept:
            return {"next": "end", "verdict": "found", "jobs": kept, "method": method,
                    "found_by": "agent", "recipe": recipe}
        if s.get("steps", 0) >= max_steps:
            return {"next": "end", "verdict": "agent's jobs failed the checks"}
        return {"next": "think",
                "feedback": "none of those passed the checks" + (f" ({why[0]})" if why else "")}

    g = StateGraph(S)
    for name, fn in (("go", go), ("read", read), ("think", think), ("extract", extract)):
        g.add_node(name, fn)
    g.add_edge(START, "go")
    g.add_conditional_edges("go", lambda s: s["next"], {"read": "read", "think": "think", "end": END})
    g.add_conditional_edges("read", lambda s: s["next"], {"think": "think", "go": "go", "end": END})
    g.add_conditional_edges("think", lambda s: s["next"],
                            {"go": "go", "extract": "extract", "think": "think", "end": END})
    g.add_conditional_edges("extract", lambda s: s["next"], {"think": "think", "end": END})
    return g.compile()


def run(tab: Tab, llm, budget, company: dict, max_steps: int = 4) -> S:
    app = build(tab, llm, budget, max_steps=max_steps)
    start = {"name": company["name"], "domain": company.get("domain") or "",
             "goto": {"open": company["url"]}, "steps": 0, "hops": 0, "trail": [], "tokens": 0,
             "calls": []}
    return app.invoke(start, {"recursion_limit": 60})
