"""Add one job by its link: the jobs page's Add job button.

Crawler first, then the browser, AI only when both fail:
  1. The company: found in your list by the board the link is on (Greenhouse,
     Lever, Workday...) or by the link's site; else named from the posting.
  2. The job: on a board Job Radar reads, taken from that board's own list,
     exactly as a scan would save it - the same id, so the next scan does not
     add it a second time. Otherwise read from the posting's page: its JSON-LD
     JobPosting, else its meta tags and heading; a page drawn by script is
     rendered in the headless browser first.
  3. The configured AI model, only for a title or company still missing.
Then the posting is read in full (details/), as a scan reads a new one, and
saved with its role and experience. It is saved even when it is outside your
filters: you asked for it; the result says which rule it breaks.

Dates: added is now; posted is the posting's own date, else now (Store.upsert).
A company not in the list yet is added to it - with its board, so scans read
it from now on, when the board is one Job Radar reads.
"""
from __future__ import annotations

import html as html_mod
import json
import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import parse_qs, urlparse

from . import details, net, sources
from .companies import careers_url, detect_board
from .details import browser, page
from .details.dates import parse_date
from .details.text import one_line
from .portals import host_of, is_portal_url
from .store import Store


class AddError(Exception):
    """Why the link could not be added, in words for the page."""


_URL = re.compile(r"https?://[^\s<>\"']+", re.I)


def link_in(text: str) -> str:
    """The first web link in what was pasted, "" when there is none."""
    m = _URL.search(text or "")
    return m.group(0).rstrip(").,;]}>") if m else ""


# --- what the posting's page says about itself ----------------------------------

@dataclass
class Seen:
    title: str = ""
    company: str = ""
    location: str = ""
    posted_at: float | None = None
    domain: str = ""             # the company's own site, when the posting names it


_VALUE = r"(\"[^\"]*\"|'[^']*')"         # an attribute value in either quotes


def _meta(h: str, name: str) -> str:
    n = re.escape(name)
    m = (re.search(rf"<meta\b[^>]*?(?:property|name)\s*=\s*[\"']{n}[\"'][^>]*?content\s*=\s*{_VALUE}", h, re.I)
         or re.search(rf"<meta\b[^>]*?content\s*=\s*{_VALUE}[^>]*?(?:property|name)\s*=\s*[\"']{n}[\"']",
                      h, re.I))
    return one_line(html_mod.unescape(m.group(1)[1:-1])) if m else ""


def _tag(h: str, tag: str) -> str:
    m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}\s*>", h, re.S | re.I)
    return one_line(html_mod.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))) if m else ""


# Words that name the page, not the job: "Careers", "Job Details", "SmartRecruiters"
_PAGE_WORDS = re.compile(
    r"^(?:careers?|jobs?|job (?:details|description|opening|openings|board)|open (?:positions|roles)|"
    r"positions|openings|current openings|apply|home|join us|join the team|join our team|we'?re hiring|"
    r"career site|careers? page|"
    r"smartrecruiters|lever|greenhouse|workday|ashby|workable|linkedin|naukri|indeed)$", re.I)
_TRAILING = re.compile(r"\s*\b(?:job details|job description|jobs? in [\w ,]+|careers?)\s*$", re.I)
_SEP = re.compile(r"(\s+[|\-–—@:]\s+|\s+at\s+)")


def _same(a: str, b: str) -> bool:
    """The same name, give or take a word: "Wadhwani AI LEHS" and "Wadhwani AI"."""
    a, b = re.sub(r"[^a-z0-9]", "", a.lower()), re.sub(r"[^a-z0-9]", "", b.lower())
    short, long_ = sorted((a, b), key=len)
    return bool(short) and short in long_ and len(short) >= max(3, 0.6 * len(long_))


def job_title(text: str, company: str = "", site: str = "") -> str:
    """A job title out of a page title: "Hevo Data - Associate SDE" ->
    "Associate SDE". "" when what is left names the page, not a job."""
    parts = _SEP.split(one_line(text))
    words = parts[0::2]
    seps = parts[1::2]

    def page_part(p: str) -> bool:
        p = p.strip()
        return (not p or bool(_PAGE_WORDS.match(p)) or _same(p, company) or _same(p, site)
                or bool(re.search(r"\bcareers?\b|\bjobs\b|career site|hiring", p, re.I)))
    for i, w in enumerate(words):          # "<title> Job Details | <site>": the title ends there
        if re.search(r"\bjob (?:details|description)\s*$", w, re.I):
            words, seps = words[:i + 1], seps[:i]
            break
    while len(words) > 1 and page_part(words[0]):
        words, seps = words[1:], seps[1:]
    while len(words) > 1 and page_part(words[-1]):
        words, seps = words[:-1], seps[:-1]
    out = words[0] + "".join(s + w for s, w in zip(seps, words[1:]))
    out = _TRAILING.sub("", out).strip(" -|:")
    rest = out[len(company):].strip(" -|:") if company else ""
    if " " in company and out.lower().startswith(company.lower() + " ") and " " in rest:
        out = rest                         # "Bosch Group UX Designer" - not "Data Engineer" of Data
    if (not re.search(r"[A-Za-z]{2}", out) or len(out) > 150 or _PAGE_WORDS.match(out)
            or re.search(r"\bjobs\b|\bcareers?\b|\bopenings\b|\bpositions\b|\bvacancies\b", out, re.I)   # a list of jobs, not one
            or out.lower() in {company.lower(), site.lower()}):
        return ""
    return out


def company_name(text: str) -> str:
    """"JFrog Career Site" -> "JFrog"; "" for a job site's own name."""
    name = re.sub(r"\s*[-|–]?\s*(?:careers?(?: site| page)?|jobs|job board|hiring)\s*$", "",
                  one_line(text), flags=re.I).strip(" -|")
    return "" if not name or _PAGE_WORDS.match(name) else name


def identify(h: str, company: str = "") -> Seen:
    """Title, company, place and date from the page's own data, else its tags.
    company: the name your list has for it, to take out of a page title."""
    s = Seen()
    posts = page.jobpostings(h or "")
    if posts:
        p = posts[0]
        s.title = one_line(p.get("title") if isinstance(p.get("title"), str) else "")
        org = p.get("hiringOrganization")
        if isinstance(org, dict):
            s.company = company_name(str(org.get("name") or ""))
            site = org.get("sameAs") or org.get("url") or ""
            host = host_of(site if isinstance(site, str) else "")
            s.domain = _root(host) if host and not is_portal_url(site) else ""
        elif isinstance(org, str):
            s.company = company_name(org)
        s.location = page._address(p.get("jobLocation"))
        s.posted_at = parse_date(p.get("datePosted"))
    site = _meta(h, "og:site_name")
    if not s.company or (len(s.company) <= 5 and " " not in s.company and company_name(site)):
        s.company = company_name(site) or s.company          # "MSIL" -> "Maruti Suzuki India Limited"
    if not s.title:
        for text in (_meta(h, "og:title"), _meta(h, "twitter:title"), _tag(h, "title"), _tag(h, "h1")):
            s.title = job_title(text, company or s.company, site)
            if s.title:
                break
    return s


# --- the company --------------------------------------------------------------

def _root(host: str) -> str:
    """'careers.acme.co.in' -> 'acme.co.in': the site a careers host belongs to."""
    parts = host.split(".")
    keep = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "net", "org", "ac", "gov", "edu") else 2
    return ".".join(parts[-keep:])


def known_company(store: Store, board: str, slug: str, url: str) -> dict | None:
    """The company in your list this link belongs to: by its board, else by
    its careers site (a Greenhouse job shown on join.jfrog.com)."""
    if board != "other" and slug:
        row = store.db.execute("SELECT * FROM companies WHERE board = ? AND lower(slug) = lower(?)",
                               (board, slug)).fetchone()
        # ...or kept with only that board's link, as a company Job Radar did not read then
        row = row or store.db.execute(
            "SELECT * FROM companies WHERE lower(rtrim(careers_url, '/')) = lower(?)",
            (careers_url(board, slug).rstrip("/"),)).fetchone()
        # On a job board the site is the board's, not the company's: no site match.
        return dict(row) if row else None
    host = host_of(url)
    if not host or is_portal_url(url):
        return None
    rows = [dict(r) for r in store.db.execute("SELECT * FROM companies")]
    # The same careers site. A host many companies share (ats.rippling.com/<company>/...)
    # needs the company's part of the path to agree; a company's own site needs none.
    seg = _first_segment(url)
    same = [r for r in rows if host in (host_of(r["careers_url"]), host_of(r["slug"]) if "." in r["slug"] else "")]
    own = [r for r in same if seg and seg in (_first_segment(r["careers_url"]), _first_segment(r["slug"]))]
    if own:
        return own[0]
    if len(same) == 1 and not _first_segment(same[0]["careers_url"]):
        return same[0]
    if same:
        return None                        # a shared host, none of them this company
    root = _root(host)
    for r in rows:                         # the same company site: careers.acme.com and acme.com
        if r["domain"] and _root(host_of(r["domain"])) == root:
            return r
    return None


_GENERIC_PATH = re.compile(r"^(?:[a-z]{2}(?:[-_][a-z]{2})?|careers?|jobs?|search|openings|positions|"
                           r"apply|global|join|work-with-us|hcmui|candidateexperience|ms|candidate)$", re.I)


def _first_segment(url: str) -> str:
    """The first part of a link's path that is not a language or a word
    like "careers": the company's name on a shared careers host."""
    if "//" not in (url or ""):
        return ""
    for part in urlparse(url).path.split("/"):
        if part and not _GENERIC_PATH.match(part):
            return part.lower()
    return ""


def _pretty(slug: str) -> str:
    """'hevodata' -> 'Hevodata', 'blue-matter' -> 'Blue Matter'."""
    word = re.split(r"[/.]", slug)[0]
    return " ".join(w.capitalize() for w in re.split(r"[-_]+", word) if w)


def _greenhouse_board(url: str, names: list[str]) -> str:
    """The Greenhouse board behind a company page showing one of its jobs
    ("...?gh_jid=123"): the board names the site and company suggest, tried
    on Greenhouse's API. "" when none has the job."""
    jid = (parse_qs(urlparse(url).query).get("gh_jid") or [""])[0]
    if not jid.isdigit():
        return ""
    host = host_of(url)
    tries = [p for p in host.split(".") if p not in ("www", "careers", "jobs", "join", "boards", "com", "in",
                                                    "io", "co", "ai")][:2]
    for n in names:
        core = re.sub(r"[^a-z0-9]", "", n.lower())
        tries += [core, re.sub(r"(inc|labs|technologies|tech|india)$", "", core)]
    for tok in dict.fromkeys(t for t in tries if t):
        try:
            data = net.json(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs/{jid}")
        except Exception:  # noqa: BLE001 - not this board: try the next
            continue
        if data.get("id"):
            return tok
    return ""


# --- the job in its board's list ---------------------------------------------------

_ID_PARAMS = ("gh_jid", "job", "jobid", "job_id", "jid", "id", "req", "requisitionid", "token")
_LOCALE = re.compile(r"/[a-z]{2}-[A-Z]{2}(?=/)")


def _key(url: str) -> str:
    """A link as a board might list it: no www, locale, tracking or slash."""
    u = urlparse(url or "")
    path = _LOCALE.sub("", u.path).rstrip("/").lower()
    q = parse_qs(u.query)
    ids = "&".join(f"{k}={q[k][0]}" for k in sorted(q) if k.lower() in _ID_PARAMS)
    return f"{(u.hostname or '').lower().removeprefix('www.')}{path}?{ids}"


def _ids(url: str) -> set[str]:
    """The posting's own ids in a link: a UUID, a long number, "R39284"."""
    u = urlparse(url or "")
    q = parse_qs(u.query)
    text = u.path + " " + " ".join(q[k][0] for k in q if k.lower() in _ID_PARAMS)
    found = set(re.findall(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text.lower()))
    found |= {m.lower() for m in re.findall(r"(?<![A-Za-z0-9])[A-Za-z]{0,4}[-_]?\d{5,}(?![0-9])", text)}
    return found


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def match(jobs: list[dict], links: list[str], title: str = "") -> dict | None:
    """The listed job a link points at: the same link, else the same
    posting id in it, else - only when one job has it - the same title."""
    keys = {_key(u) for u in links if u}
    for j in jobs:
        if _key(j.get("url") or "") in keys:
            return j
    ids = set().union(*(_ids(u) for u in links if u))
    if ids:
        hits = [j for j in jobs if ids & _ids(j.get("url") or "")]
        if len(hits) == 1:
            return hits[0]
    if title:
        hits = [j for j in jobs if _norm_title(j.get("title")) == _norm_title(title)]
        if len(hits) == 1:
            return hits[0]
    return None


# --- AI, the last resort -------------------------------------------------------

def ask_ai(cfg: dict, url: str, text: str) -> Seen:
    """Title, company and place from the configured model, when the page's
    own data and tags gave none. Seen() when there is no model or no answer."""
    from .main import get_scorer           # local: main imports a lot
    try:
        scorer = get_scorer(cfg)
    except Exception:  # noqa: BLE001 - no key, no model: nothing to ask
        return Seen()
    if scorer is None or not hasattr(scorer, "complete") or len(text) < 40:
        return Seen()
    prompt = ("Below is the text of one job posting's web page. Reply with JSON only: "
              '{"title": "<the job title>", "company": "<the hiring company>", '
              '"location": "<city, country or Remote>"}. Use "" for anything the page does not say.\n\n'
              f"Link: {url}\n\nPage text:\n{text[:5000]}")
    try:
        reply = scorer.complete(prompt, max_tokens=1200)
        got = json.loads(re.search(r"\{.*\}", reply or "", re.S).group(0))
    except Exception:  # noqa: BLE001 - rate limit, no JSON: the caller says it could not read the page
        return Seen()
    return Seen(title=one_line(str(got.get("title") or ""))[:150],
                company=company_name(str(got.get("company") or ""))[:80],
                location=one_line(str(got.get("location") or ""))[:120])


# --- adding --------------------------------------------------------------------

def _saved(store: Store, url: str) -> dict | None:
    row = store.db.execute("SELECT * FROM jobs WHERE url = ?", (url,)).fetchone()
    return dict(row) if row else None


def add(url: str, cfg: dict, store: Store, step: Callable[[str], None] = lambda _t: None) -> dict:
    """Save the job at `url`, and its company when it is not listed yet.
    step(text) is told what is being done, for the page. Raises AddError."""
    url = link_in(url)
    if not url:
        raise AddError("Paste the job's link: it starts with https://")
    row = _saved(store, url)
    if row:
        store.upsert([row])                # seen again: open, if it had closed
        return {"job": row, "existed": True, "read_by": "saved before",
                "company": {"name": row["company"], "result": "listed", "board": ""}, "outside": ""}

    board, slug = detect_board(url)
    readable = board in sources.BOARDS and bool(slug)
    company = known_company(store, board, slug, url)
    portal = is_portal_url(url)

    # The posting's page: what it says about itself.
    step("Opening the job's page…")
    final, html = url, ""
    try:
        final, html = net.page(url, limit=800_000)
    except Exception as e:  # noqa: BLE001 - a board's list may still have it
        fetch_error = f"{type(e).__name__}: {e}"[:160]
    else:
        fetch_error = ""
    if final != url and re.search(r"not[_-]?found|no[_-]?longer|expired|job[_-]?closed|unavailable",
                                  final, re.I):
        raise AddError(f"That job is no longer open: the site sent the link on to {final}")
    if re.search(r"\b(?:404|410)\b", fetch_error) and not (board in sources.BOARDS and slug):
        raise AddError(f"That link answers \"not found\": the job may be closed ({fetch_error}).")
    seen = identify(html, company["name"] if company else "")
    read_by = "page"

    # The Greenhouse board behind a company page showing one of its jobs.
    if not readable and "gh_jid=" in url:
        tok = _greenhouse_board(url, [n for n in (company and company["name"], seen.company) if n])
        if tok:
            board, slug, readable = "greenhouse", tok, True
            company = company or known_company(store, board, slug, url)
    if company and company["board"] in sources.BOARDS and company["slug"] and not readable:
        board, slug, readable = company["board"], company["slug"], True     # its listed reader

    name = (company["name"] if company else "") or seen.company
    job = None
    if readable:
        where = "careers page's" if board in ("page", "browser", "phenom", "successfactors") else board
        step(f"Finding it in the {where} job list…")
        listed, err = sources.fetch_company({"name": name or _pretty(slug), "board": board, "slug": slug})
        job = match(listed, [url, final], seen.title) if not err else None
        if job:
            read_by = f"{where} job list"
            if not name and job.get("url") and job["url"] != url:
                # The page pasted (an /apply form) named no company: the
                # posting's own page may. The id carries the name, so it is
                # worked out again with the one the company is saved under.
                try:
                    name = identify(net.page(job["url"], limit=800_000)[1]).company
                except Exception:  # noqa: BLE001 - the board's name for it will do
                    pass
            name = name or _pretty(slug)
            if name != job["company"]:
                job.update(company=name, id=sources._job_id(name, job["title"], job["url"]))

    if job is None:
        if not seen.title or not name:
            step("Opening it in the browser…")
            shown = browser.render(url)
            if shown:
                more = identify(shown, name)
                seen.title = seen.title or more.title
                seen.company = seen.company or more.company
                seen.location = seen.location or more.location
                seen.posted_at = seen.posted_at or more.posted_at
                seen.domain = seen.domain or more.domain
                html = shown if len(shown) > len(html) else html
                read_by = "browser"
        name = name or seen.company
        if not seen.title or not name:
            step("Asking the AI to read the page…")
            ai = ask_ai(cfg, url, page.main_text(html) if html else "")
            if ai.title or ai.company:
                read_by = "AI"
            seen.title = seen.title or ai.title
            seen.location = seen.location or ai.location
            name = name or ai.company
        if not name and portal:
            raise AddError("That link is on a job site and its page does not say which company is "
                           "hiring. Paste the link from the company's own careers page.")
        name = name or (_pretty(slug) if slug else "") or _pretty(_root(host_of(url)))
        if not seen.title:
            why = f" ({fetch_error})" if fetch_error else ""
            raise AddError(f"Could not read the job's title from that page{why}. "
                           "Check the link opens the job itself, not a list of jobs.")
        source = board if board in sources.BOARDS else "page"
        job = sources._norm(name, seen.title, url, seen.location, seen.posted_at, "", source)

    # Already saved under the id a scan gives it (the list's link differs)?
    old = store.db.execute("SELECT * FROM jobs WHERE id = ?", (job["id"],)).fetchone()
    if old:
        store.upsert([dict(old)])
        return {"job": dict(old), "existed": True, "read_by": "saved before",
                "company": {"name": old["company"], "result": "listed", "board": board}, "outside": ""}

    domain = (company or {}).get("domain") or seen.domain or (
        "" if portal or board != "other" else _root(host_of(final or url)))
    job["domain"] = job.get("domain") or domain
    job["posted_at"] = job.get("posted_at") or seen.posted_at
    job["location"] = job.get("location") or seen.location

    # The whole posting, as a scan reads a new one.
    step("Reading the whole posting…")
    if details.needs_page(job):
        details.apply(job, details.read(job, render=True))
    details.complete(job)
    if not (job.get("description") or "").strip() and not read_by.endswith("job list"):
        raise AddError("No job posting could be read at that link: the job may be closed, "
                       "or the link opens a list of jobs rather than one.")
    outside = _fit(job, cfg)

    step("Saving it…")
    store.upsert([job])
    # The careers page: the job's link without the job, as a scan would read it.
    base = careers_url(board, slug) if readable else (
        "" if portal else f"{urlparse(final or url).scheme}://{host_of(final or url)}")
    result = "listed"
    if company is None:
        result = store.upsert_company({
            "name": name, "board": board if readable else "other", "slug": slug if readable else "",
            "careers_url": base, "domain": domain, "source": "added by link",
            "note": "added with a job link" + ("" if readable else ": its careers site is not read yet"),
        })
    elif base and company["board"] == "other" and company["careers_url"].rstrip("/") != base.rstrip("/"):
        # Listed, but with another careers page (or none): this link's is the one
        # that works. On a board Job Radar reads, scans read it from now on.
        change = {"name": company["name"], "careers_url": base}
        if readable:
            change.update(board=board, slug=slug, enabled=1)
        result = store.upsert_company(change)
    saved = dict(store.db.execute("SELECT * FROM jobs WHERE id = ?", (job["id"],)).fetchone())
    return {"job": saved, "existed": False, "read_by": read_by, "outside": outside,
            "company": {"name": name, "result": result, "board": board if readable else "other",
                        "careers_url": base}}


def _fit(job: dict, cfg: dict) -> str:
    """The job's role and experience, as a scan saves them, and the first of
    your filter rules it breaks ("" when none) - it is saved either way."""
    from .experience import check as check_experience
    from .main import DROP, filter_reason, job_role, remote_blocked
    f = cfg.get("filters", {})
    role = job_role(job, cfg) if f.get("roles") else {}
    if role:
        job.update(role)
    verdict = check_experience(job, f.get("max_required_years"))
    job["experience"] = details.years_label(verdict.years)
    why = filter_reason(job, f) or ("skills" if role is None else "") or (
        "remote" if remote_blocked(job, f) else "") or ("experience" if verdict.decision == "over" else "")
    return DROP.get(why, "")


def find_reader(store: Store, name: str) -> str:
    """For a company added with a careers site Job Radar does not read yet:
    look for its careers page and a reader for it, so scans read it from now
    on (discover.run_pages, for this one company). Returns the board found, or ""."""
    import time

    from .discover import find_careers_page, reader_for
    row = store.db.execute("SELECT * FROM companies WHERE lower(name) = lower(?)", (name,)).fetchone()
    if row is None or row["board"] != "other" or not row["domain"]:
        return ""
    try:
        start = find_careers_page(row["domain"])
        got = reader_for(row["name"], start) if start and not is_portal_url(start) else None
    except Exception:  # noqa: BLE001 - an odd site: it stays as it is
        return ""
    if not got:
        return ""
    store.db.execute(
        "UPDATE companies SET board = ?, slug = ?, careers_url = ?, enabled = 1, note = ?, "
        "india_jobs = ?, india_tech_jobs = ?, checked_at = ? WHERE id = ?",
        (got["board"], got["slug"], careers_url(got["board"], got["slug"]) or got["slug"],
         "added with a job link; read via its careers page" if got["board"] == "page"
         else "added with a job link; board found on its careers page",
         got["india"], got["tech"], time.time(), row["id"]))
    store.db.commit()
    return got["board"]
