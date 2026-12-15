"""The agent trial: on companies whose careers page gives the plain reader
nothing, how many does a browser alone recover, and how many more does the
model-driven agent recover, at what token cost?

    python -m jobradar.agent.pilot              # 100 companies, resumable
    python -m jobradar.agent.pilot --no-agent   # browser only, no tokens

Each company climbs a ladder and stops at the first rung that finds jobs:
  A  plain    the `page` reader as a scan runs it today (one HTTP request)
  B  browser  the page after its scripts ran: hosted boards it embeds or
              calls, JobPosting data and job links in the rendered HTML
  C  agent    the model reads the page and opens, clicks or extracts

Read-only for companies and jobs: nothing found here is saved to them. Token
spend IS recorded in the daily budget, so a scan the same day sees it. Results
land in agent-pilot/: results.jsonl (one line per company, last line wins),
decisions.jsonl (every model call with its outcome - training data for a
smaller model) and report.md.
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from .. import net, sources
from ..budget import Budget
from ..llm import LLM
from ..portals import is_portal_url
from . import extract as ex
from . import graph
from .browse import Browser

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "agent-pilot"
RETRY = ("not tried: token budget", "stopped: token budget", "stopped: rate limited")


class Capped:
    """The daily budget, minus a margin left for the day's own scans."""

    def __init__(self, budget: Budget, leave: int):
        self.b, self.leave = budget, leave

    def can_afford(self, tokens: int) -> bool:
        return self.b.remaining() - self.leave >= tokens

    def record(self, tokens: int) -> None:
        self.b.record(tokens)


def pick_sample(db_path: Path, n: int, seed: int) -> list[dict]:
    path = OUT / "sample.json"
    if path.exists():
        return json.loads(path.read_text())
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT c.id, c.name, c.slug, c.domain FROM companies c JOIN boards b ON b.company = c.name "
        "WHERE c.board = 'page' AND c.enabled = 1 AND b.job_count = 0 ORDER BY c.id").fetchall()
    rows = [r for r in rows if r[2].startswith("http") and not is_portal_url(r[2])]
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    sample = [{"id": r[0], "name": r[1], "url": r[2], "domain": r[3] or ""} for r in picked]
    OUT.mkdir(exist_ok=True)
    path.write_text(json.dumps(sample, indent=1))
    return sample


def plain(c: dict) -> dict:
    jobs, err = sources.fetch_company({"name": c["name"], "board": "page", "slug": c["url"]})
    return {**ex.counts(jobs), "error": err, "titles": [j["title"] for j in jobs[:5]]}


def _walk(data, path):
    for p in path:
        data = data[p]
    return data


def repeatable(name: str, method: str, recipe: dict, found: int) -> str:
    """Can the next scan get these jobs back without the model?"""
    if method == "ats":
        return f"free: {recipe['board']} adapter"
    try:
        if method == "page":
            jobs, err = sources.fetch_company({"name": name, "board": "page", "slug": recipe["url"]})
            return ("free: plain reader on the page the agent reached" if jobs and not err
                    else "browser each scan")
        if method == "api":
            if recipe["method"] == "GET":
                data = net.json(recipe["url"])
            else:
                data = net.post_json(recipe["url"], json.loads(recipe["body"] or "{}"))
            api = type("A", (), {"items": _walk(data, recipe["path"])})
            jobs = ex.from_api(name, recipe["url"], api, recipe["fields"])
            return "free: call the API directly" if jobs else "browser each scan (API needs the page)"
    except Exception as e:  # noqa: BLE001
        return f"browser each scan ({type(e).__name__})"
    return "model each scan (until a selector recipe is learned)"


def load_results() -> dict[int, dict]:
    path = OUT / "results.jsonl"
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["id"]] = r
    return out


def run(n: int, seed: int, leave: int, max_steps: int, use_agent: bool) -> None:
    OUT.mkdir(exist_ok=True)
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())["llm"]
    db_path = ROOT / "jobradar.db"
    sample = pick_sample(db_path, n, seed)
    done = load_results()
    todo = [c for c in sample if c["id"] not in done or done[c["id"]]["verdict"] in RETRY]
    print(f"{len(sample)} sampled, {len(sample) - len(todo)} already done, {len(todo)} to run")
    if not todo:
        report()
        return

    budget = Capped(Budget(sqlite3.connect(db_path, timeout=30), cfg.get("daily_token_limit", 90000)),
                    leave)
    if not use_agent:
        budget.can_afford = lambda t: False          # browser rung only
    llm = LLM(cfg["provider"], cfg["model"], cfg.get("model_params"))
    print(f"model {cfg['provider']}/{cfg['model']}; spendable for the agent now: "
          f"{max(0, budget.b.remaining() - leave):,} tokens")

    with ThreadPoolExecutor(max_workers=12) as pool:   # rung A for all of them at once
        plains = dict(zip((c["id"] for c in todo), pool.map(plain, todo)))

    browser = Browser()
    try:
        for k, c in enumerate(todo, 1):
            t0 = time.time()
            rec = {"id": c["id"], "name": c["name"], "url": c["url"], "domain": c["domain"],
                   "plain": plains[c["id"]]}
            if plains[c["id"]]["jobs"]:
                rec.update(verdict="found", found_by="plain", method="page", jobs_found=plains[c["id"]],
                           repeat="free: the reader already works (the stored 0 was stale)",
                           titles=plains[c["id"]]["titles"], steps=0, tokens=0, trail=[])
            else:
                tab = browser.tab()
                try:
                    s = graph.run(tab, llm, budget, c, max_steps=max_steps)
                except Exception as e:  # noqa: BLE001 - one odd site must not end the trial
                    s = {"verdict": f"crashed: {type(e).__name__}: {str(e)[:80]}", "jobs": []}
                    try:
                        browser.close()
                    except Exception:  # noqa: BLE001
                        pass
                    browser = Browser()
                finally:
                    tab.close()
                jobs = s.get("jobs") or []
                rec.update(verdict=s.get("verdict", "?"), found_by=s.get("found_by", ""),
                           method=s.get("method", ""), recipe=s.get("recipe"),
                           jobs_found=ex.counts(jobs), steps=s.get("steps", 0),
                           tokens=s.get("tokens", 0), trail=s.get("trail", []),
                           titles=[f"{j['title']} | {j.get('location') or '-'}" for j in jobs[:8]])
                rec["repeat"] = (repeatable(c["name"], rec["method"], rec["recipe"] or {}, len(jobs))
                                 if jobs else "")
                with (OUT / "decisions.jsonl").open("a") as f:
                    for call in s.get("calls") or []:
                        f.write(json.dumps({"company": c["name"], "prompt": "v1", **call,
                                            "outcome": rec["verdict"], "found": bool(jobs)}) + "\n")
            rec["seconds"] = round(time.time() - t0, 1)
            rec["ts"] = time.time()
            with (OUT / "results.jsonl").open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            jf = rec["jobs_found"]
            print(f"[{k}/{len(todo)}] {c['name'][:40]:40} {rec['verdict'][:38]:38} "
                  f"{rec.get('found_by') or '':8} jobs={jf['jobs']:<3} india={jf['india']:<3} "
                  f"tok={rec['tokens']:<5} {rec['seconds']}s", flush=True)
    finally:
        browser.close()
    report()


def report() -> None:
    rows = list(load_results().values())
    by = lambda key: [r for r in rows if r.get("found_by") == key and r["jobs_found"]["jobs"]]  # noqa: E731
    lev = {k: by(k) for k in ("plain", "browser", "agent")}
    quiet = [r for r in rows if r["verdict"] == "board found, no openings now"]
    agent_runs = [r for r in rows if r.get("steps")]
    tokens = sum(r.get("tokens", 0) for r in rows)
    untried = [r for r in rows if r["verdict"] in RETRY]

    def tot(rs, k):
        return sum(r["jobs_found"].get(k, 0) for r in rs)

    verdicts: dict[str, int] = {}
    for r in rows:
        if not r["jobs_found"]["jobs"] and r not in quiet:
            v = r["verdict"].split(":")[0] if r["verdict"].startswith(("unreachable", "crashed", "model error")) \
                else r["verdict"]
            verdicts[v] = verdicts.get(v, 0) + 1
    repeat: dict[str, int] = {}
    for r in rows:
        if r["jobs_found"]["jobs"]:
            key = r["repeat"].split(" (")[0]
            repeat[key] = repeat.get(key, 0) + 1

    found = sum(len(v) for v in lev.values())
    lines = [
        "# Crawl agent trial", "",
        f"{len(rows)} companies whose careers page gave the plain reader 0 jobs "
        f"(random sample of the 3,530 enabled `page` companies with 0 jobs). "
        f"Model: see the run log. Tokens spent: **{tokens:,}**.", "",
        "## Where jobs were found", "",
        "India jobs count only a place the job itself names; 'India assumed' is the page "
        "reader's guess for a job with no place on a page that mentions India.", "",
        "| Rung | Companies | Jobs | India jobs | India tech | India assumed | Tokens |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k, label in (("plain", "A. plain reader today (stored 0 was stale)"),
                     ("browser", "B. browser, no model"), ("agent", "C. agent (model)")):
        lines.append(f"| {label} | {len(lev[k])} | {tot(lev[k], 'jobs')} | {tot(lev[k], 'india')} | "
                     f"{tot(lev[k], 'india_tech')} | {tot(lev[k], 'india_assumed')} | "
                     f"{sum(r.get('tokens', 0) for r in lev[k]):,} |")
    lines.append(f"| **Total with jobs** | **{found}** | **{sum(tot(v, 'jobs') for v in lev.values())}** | "
                 f"**{sum(tot(v, 'india') for v in lev.values())}** | "
                 f"**{sum(tot(v, 'india_tech') for v in lev.values())}** | "
                 f"**{sum(tot(v, 'india_assumed') for v in lev.values())}** | |")
    lines += ["", f"Also: **{len(quiet)}** companies turned out to have a real hosted board with "
              f"no openings today (a proper reader now, jobs will show when they post).", "",
              "## Why the rest found nothing", "", "| Outcome | Companies |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(verdicts.items(), key=lambda x: -x[1])]
    lines += ["", "## Can the next scan repeat it without the model?", "",
              "| How | Companies |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(repeat.items(), key=lambda x: -x[1])]
    calls = sum(r.get("steps", 0) for r in rows)
    lines += ["", "## Cost", "",
              f"- Model calls: {calls} across {len(agent_runs)} companies "
              f"({tokens / calls:,.0f} tokens per call)" if calls else "- Model calls: 0",
              f"- Tokens per company the agent ran on: {tokens / len(agent_runs):,.0f}" if agent_runs else "",
              f"- Tokens per company the agent rescued: {tokens / len(lev['agent']):,.0f}"
              if lev["agent"] else "",
              f"- Not reached for lack of tokens today: {len(untried)} (rerun the same command "
              f"tomorrow to finish)" if untried else "",
              f"- Wall time: {sum(r.get('seconds', 0) for r in rows) / 60:.0f} min", "",
              "## Every company that gave jobs", "",
              "| Company | Rung | How | Jobs | India | Repeat | First titles |",
              "|---|---|---|---:|---:|---|---|"]
    for r in sorted((r for r in rows if r["jobs_found"]["jobs"]), key=lambda r: r["found_by"]):
        t = "; ".join(x.split(" | ")[0] for x in r["titles"][:4]).replace("|", "/")
        lines.append(f"| {r['name']} | {r['found_by']} | {r.get('method', '')} | {r['jobs_found']['jobs']} | "
                     f"{r['jobs_found']['india']} | {r['repeat'].split(' (')[0]} | {t[:120]} |")
    (OUT / "report.md").write_text("\n".join(x for x in lines if x is not None) + "\n")
    print(f"\nreport: {OUT / 'report.md'}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--leave", type=int, default=8000, help="tokens left for today's own scans")
    p.add_argument("--max-steps", type=int, default=4, help="model calls per company")
    p.add_argument("--no-agent", action="store_true", help="browser rung only: spend no tokens")
    p.add_argument("--report", action="store_true", help="only rewrite report.md")
    a = p.parse_args()
    if a.report:
        report()
    else:
        run(a.n, a.seed, a.leave, a.max_steps, not a.no_agent)


if __name__ == "__main__":
    main()
