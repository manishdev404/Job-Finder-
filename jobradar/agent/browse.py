"""A browser tab the crawl agent drives.

It opens a page, waits for its scripts, and hands back a View: the page's
links and buttons (numbered, so a model can name one), the visible text, the
addresses the page requested (an embedded job board shows up there even when
it is not in the HTML), and every JSON list the page loaded (most modern
careers pages fetch their openings from an API, and that API is the most
reliable thing to read next time).

Playwright's sync API is bound to the thread that started it: make the Browser
and every Tab in the same thread.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..net import BROWSER

_COLLECT = r"""
() => {
  const out = [], seen = new Set();
  let i = 0;
  for (const el of document.querySelectorAll('a[href], button, [role=button], [role=tab]')) {
    const r = el.getBoundingClientRect();
    if (!r.width && !r.height) continue;
    const text = (el.innerText || el.getAttribute('aria-label') || el.title || '')
      .replace(/\s+/g, ' ').trim();
    const href = el.tagName === 'A' ? el.href : '';
    if (!text && !href) continue;
    const key = text + '|' + href;
    if (seen.has(key)) continue;
    seen.add(key);
    el.setAttribute('data-jr', String(i));
    out.push({i: i, tag: el.tagName.toLowerCase(), text: text.slice(0, 90), href: href});
    if (++i >= 800) break;
  }
  return {
    links: out,
    frames: [...document.querySelectorAll('iframe[src]')].map(f => f.src),
    text: (document.body ? document.body.innerText : '').replace(/\s+/g, ' ').trim().slice(0, 30000),
    title: document.title || '',
  };
}
"""

_MAX_JSON_BYTES = 3_000_000
_TITLE_KEY = re.compile(r"title|name|position|designation|role|requisition|opening|job", re.I)


@dataclass
class ApiList:
    """A list of objects inside a JSON response the page loaded."""
    url: str
    method: str
    body: str | None
    path: list            # keys from the response root down to the list
    items: list           # the list itself
    keys: list[str]       # keys seen in its first items

    def describe(self, n: int) -> str:
        first = json.dumps(self.items[0], ensure_ascii=False, default=str)[:220] if self.items else ""
        return (f"(A{n}) {self.method} {self.url[:120]} -> {len(self.items)} items, "
                f"keys: {', '.join(self.keys[:14])}; first: {first}")


@dataclass
class View:
    url: str = ""
    title: str = ""
    html: str = ""
    text: str = ""
    links: list[dict] = field(default_factory=list)
    frames: list[str] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    apis: list[ApiList] = field(default_factory=list)
    error: str = ""


def _lists_in(obj, path=(), depth=0, out=None) -> list[tuple[list, list]]:
    """(path, list) for every list of objects down to depth 4."""
    out = [] if out is None else out
    if depth > 4:
        return out
    if isinstance(obj, list):
        dicts = [x for x in obj[:50] if isinstance(x, dict)]
        if dicts and len(dicts) >= len(obj[:50]) * 0.8:
            out.append((list(path), obj))
            for k, v in dicts[0].items():           # a list of groups, each with its jobs
                if isinstance(v, (list, dict)):
                    _lists_in(v, path + (0, k), depth + 1, out)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (list, dict)):
                _lists_in(v, path + (k,), depth + 1, out)
    return out


def api_lists(url: str, method: str, body: str | None, data) -> list[ApiList]:
    found = []
    for path, items in _lists_in(data):
        keys = []
        for it in items[:5]:
            for k in it:
                if k not in keys:
                    keys.append(str(k))
        if any(_TITLE_KEY.search(k) for k in keys):
            found.append(ApiList(url, method, body, path, items, keys))
    found.sort(key=lambda a: -len(a.items))
    return found[:3]


class Browser:
    def __init__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)

    def tab(self) -> Tab:
        return Tab(self._browser)

    def close(self) -> None:
        try:
            self._browser.close()
        finally:
            self._pw.stop()


class Tab:
    """One company's session: a fresh context, so no site sees another's cookies."""

    def __init__(self, browser):
        self.ctx = browser.new_context(user_agent=BROWSER["User-Agent"],
                                       viewport={"width": 1366, "height": 900})
        self.ctx.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ("image", "media", "font")
                       else route.continue_())
        self.page = self.ctx.new_page()
        self._requests: list[str] = []
        self._responses: list = []
        self.page.on("request", lambda q: self._requests.append(q.url))
        self.page.on("response", lambda r: self._responses.append(r)
                     if r.request.resource_type in ("xhr", "fetch") else None)
        self.view = View()

    def open(self, url: str) -> View:
        self._requests, self._responses = [], []
        try:
            self.page.goto(url, timeout=20000, wait_until="domcontentloaded")
        except Exception as e:  # noqa: BLE001 - a dead or slow site is an answer, not a crash
            self.view = View(url=url, error=f"{type(e).__name__}: {str(e)[:160]}")
            return self.view
        return self._settle()

    def click(self, i: int) -> View:
        self._requests, self._responses = [], []
        try:
            self.page.click(f'[data-jr="{i}"]', timeout=6000)
        except Exception as e:  # noqa: BLE001
            self.view.error = f"click failed: {type(e).__name__}"
            return self.view
        return self._settle()

    def _settle(self) -> View:
        p = self.page
        try:
            p.wait_for_load_state("networkidle", timeout=6000)
        except Exception:  # noqa: BLE001 - a page that never goes quiet still has its content
            pass
        try:
            p.evaluate("window.scrollTo(0, document.body ? document.body.scrollHeight : 0)")
            p.wait_for_timeout(1200)
            got = p.evaluate(_COLLECT)
            html = p.content()
        except Exception as e:  # noqa: BLE001
            self.view = View(url=p.url, error=f"{type(e).__name__}: {str(e)[:160]}")
            return self.view
        apis = []
        for r in self._responses[:60]:
            try:
                if "json" not in (r.headers.get("content-type") or ""):
                    continue
                raw = r.body()
                if len(raw) > _MAX_JSON_BYTES:
                    continue
                apis += api_lists(r.url, r.request.method, r.request.post_data, json.loads(raw))
            except Exception:  # noqa: BLE001 - an unreadable response is skipped
                continue
        apis.sort(key=lambda a: -len(a.items))
        self.view = View(url=p.url, title=got["title"], html=html, text=got["text"],
                         links=got["links"], frames=got["frames"],
                         requests=list(dict.fromkeys(self._requests)), apis=apis[:6])
        return self.view

    def close(self) -> None:
        try:
            self.ctx.close()
        except Exception:  # noqa: BLE001
            pass
