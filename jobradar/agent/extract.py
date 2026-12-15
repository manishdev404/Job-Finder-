"""The free readers the agent tries before it spends a token, and the checks
every result must pass before it counts.

Free, in order of trust:
  ats   a hosted job board named anywhere the browser saw it (links, frames,
        requests, HTML) -> read with the board's own adapter
  page  the generic careers-page reader, on the HTML after scripts ran
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .. import sources
from ..boards_more import _INDIA, _is_aggregator, page_jobs
from ..companies import _TECH
from ..discover import _PHENOM_BASE, _SUCCESSFACTORS, _boards_in
from ..sources import _epoch, _norm
from .browse import ApiList, View

# Oracle HCM behind the company's own domain (careers.autozone.com/hcmUI/...),
# which detect_board only knows on *.oraclecloud.com.
_ORACLE_UI = re.compile(r"https?://([A-Za-z0-9.-]+)/hcmUI/CandidateExperience/[^/\s\"']+/sites/([A-Za-z0-9_]+)")
_ORACLE_API = re.compile(r"https?://([A-Za-z0-9.-]+)/hcmRestApi/resources/[^\s\"']*siteNumber=([A-Za-z0-9_]+)")
_NOT_A_TITLE = re.compile(r"^(apply|apply now|view|view all|see all|load more|show more|learn more|"
                          r"read more|details|more|next|previous|search|filter|all jobs|careers?|jobs?)$",
                          re.I)


def _assumed_india(j: dict) -> bool:
    """The page reader writes plain 'India' for a job whose place it could not
    see, when the page mentions India anywhere: a guess, right for a small
    Indian startup and wrong for a global careers page (Danone's Buenos Aires
    job came out 'India'). Counted apart, never as a found India job."""
    return j.get("source") == "page" and (j.get("location") or "").strip() == "India"


def counts(jobs: list[dict]) -> dict:
    india = [j for j in jobs if _INDIA.search(j.get("location") or "") and not _assumed_india(j)]
    return {"jobs": len(jobs), "india": len(india),
            "india_tech": sum(1 for j in india if _TECH.search(j.get("title") or "")),
            "india_assumed": sum(1 for j in jobs if _assumed_india(j))}


def ats_candidates(view: View) -> list[tuple[str, str]]:
    urls = " ".join([view.url, *view.frames, *(l["href"] for l in view.links if l["href"]),
                     *view.requests])
    found = _boards_in(urls) + _boards_in(view.html[:400_000])
    for rx in (_ORACLE_UI, _ORACLE_API):
        for m in rx.finditer(urls + " " + view.html[:400_000]):
            found.append(("oracle", f"{m.group(1)}/{m.group(2)}"))
    if _SUCCESSFACTORS.search(view.html):
        found.append(("successfactors", urlparse(view.url).netloc))
    m = _PHENOM_BASE.search(view.html) if "phApp" in view.html else None
    if m:
        found.append(("phenom", m.group(1)))
    return list(dict.fromkeys(b for b in found if not _is_aggregator(f"https://{b[1]}")))


def try_ats(name: str, cands: list[tuple[str, str]]) -> dict | None:
    """The best readable board among the candidates: most India jobs, then most
    jobs. A board that answers with no openings still counts - it is a real
    reader for this company, just quiet today."""
    best = None
    for board, slug in cands[:5]:
        if board == "page":
            continue
        jobs, err = sources.fetch_company({"name": name, "board": board, "slug": slug})
        if err:
            continue
        got = {"board": board, "slug": slug, "jobs": jobs, "india": counts(jobs)["india"]}
        if best is None or (got["india"], len(jobs)) > (best["india"], len(best["jobs"])):
            best = got
        if got["india"]:
            break
    return best


def rendered_page(name: str, view: View) -> list[dict]:
    try:
        return page_jobs(name, view.url, view.html)
    except Exception:  # noqa: BLE001 - odd markup is 'nothing found'
        return []


def _dig(item, key: str | None):
    """item[key], where key may be dotted ('location.city')."""
    if not key:
        return None
    cur = item
    for part in str(key).split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    if isinstance(cur, list):
        cur = ", ".join(str(x.get("name") or x.get("city") or x) if isinstance(x, dict) else str(x)
                        for x in cur[:4])
    elif isinstance(cur, dict):
        cur = ", ".join(str(v) for v in cur.values() if isinstance(v, (str, int)) and v)
    return cur


def from_api(name: str, page_url: str, api: ApiList, fields: dict) -> list[dict]:
    out = []
    for it in api.items[:500]:
        if not isinstance(it, dict):
            continue
        title = _dig(it, fields.get("title"))
        if not title or not isinstance(title, str):
            continue
        url = _dig(it, fields.get("url"))
        url = url if isinstance(url, str) and url.startswith("http") else page_url
        where = _dig(it, fields.get("location")) or ""
        out.append(_norm(name, title, url, str(where), _epoch(_dig(it, fields.get("posted"))), "",
                         "agent-api"))
    return out


def _seen(location: str, view: View) -> str:
    """A place the model gave is kept only when the page itself names it."""
    location = (location or "").strip()
    return location if location and location.lower() in view.text.lower() else ""


def from_links(name: str, view: View, picks: list, location: str = "") -> list[dict]:
    by_i = {l["i"]: l for l in view.links}
    location = _seen(location, view)
    out = []
    for i in picks:
        link = by_i.get(i) if isinstance(i, int) else None
        if link and link["href"]:
            out.append(_norm(name, link["text"], link["href"], location, None, "", "agent-links"))
    return out


def from_titles(name: str, view: View, titles: list, location: str = "") -> list[dict]:
    """Titles the model read off the page. Each must appear in the page's own
    text: a title the page does not show is a title the model made up."""
    text = view.text.lower()
    location = _seen(location, view)
    return [_norm(name, t, view.url, location, None, "", "agent-text")
            for t in titles if isinstance(t, str) and t.strip() and t.strip().lower() in text]


def verify(jobs: list[dict]) -> tuple[list[dict], list[str]]:
    """Drop what cannot be a posting. Returns (kept, reasons for drops)."""
    kept, why, seen = [], [], set()
    for j in jobs:
        t = (j.get("title") or "").strip()
        if not (3 <= len(t) <= 150) or _NOT_A_TITLE.match(t):
            why.append(f"not a title: {t[:40]!r}")
            continue
        if _is_aggregator(j.get("url") or ""):
            why.append(f"job portal link: {t[:40]!r}")
            continue
        key = (t.lower(), j.get("url"))
        if key in seen:
            continue
        seen.add(key)
        kept.append(j)
    return kept, why
