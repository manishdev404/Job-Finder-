"""The 2-hourly email (digest --new-only, sent after every crawl): what the
newest crawl found comes first, best match first within it, and a job is
never emailed twice - also not when its company reposts it under a new id."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jobradar.main as main
from jobradar.store import Store

CFG = {"llm": {"provider": "groq", "min_score": 0}, "email": {"to": "me@example.com"},
       "digest": {"max_jobs": 60}}
sent = []                                   # the text of each email, in order
main.digest_mod.send = lambda cfg, subject, html, text: sent.append(text)


def job(i, title, company="Acme", location="Pune"):
    return {"id": i, "company": company, "title": title, "url": f"https://x/{i}",
            "location": location, "posted_at": None, "source": "workday", "description": ""}


def titles(text):
    """Job titles in the order the email lists them."""
    return [line.split("] ", 1)[1].split(" — ")[0] for line in text.splitlines()
            if line.startswith("[")]


def crawl(s, jobs, scores):
    time.sleep(0.02)
    s.start_crawl("scan", 0, 0, 0)
    time.sleep(0.02)
    s.upsert(jobs)
    for i, score in scores.items():
        s.save_score(i, score, "")


s = Store(os.path.join(tempfile.mkdtemp(), "t.db"))

# crawl 1: three jobs, plus one the run had no budget left to score
crawl(s, [job("a", "Backend Engineer"), job("b", "Data Engineer"),
          job("c", "Software Engineer - AI", "Barclays"), job("late", "ML Engineer")],
      {"a": 9, "b": 6, "c": 7})
main.cmd_digest(CFG, s, 7, dry_run=False, new_only=True)
assert titles(sent[-1]) == ["Backend Engineer", "Software Engineer - AI", "Data Engineer"], \
    "one crawl: best match first"

# crawl 2: new jobs, a repost of c under a new id, the same new role posted twice;
# the late job from crawl 1 is scored now, and scores higher than all of them
crawl(s, [job("d", "Frontend Engineer"), job("e", "Platform Engineer"),
          job("c2", "Software  Engineer - AI ", "barclays"),
          job("h1", "QA Engineer"), job("h2", "QA Engineer")],
      {"d": 5, "e": 8, "c2": 9, "h1": 7, "h2": 7, "late": 10})
line = main.cmd_digest(CFG, s, 7, dry_run=False, new_only=True)
assert titles(sent[-1]) == ["Platform Engineer", "QA Engineer", "Frontend Engineer",
                            "ML Engineer"], \
    "the newest crawl's finds first, a job from an earlier crawl after them"
assert "2 reposts of emailed jobs left out" in line, line

# nothing new: no email, and nothing emailed before comes back
n = len(sent)
assert main.cmd_digest(CFG, s, 7, dry_run=False, new_only=True).startswith("Nothing to report")
assert len(sent) == n

# crawl 3: only a repost of a job already emailed - no email, and it is settled
crawl(s, [job("c3", "Software Engineer - AI", "Barclays")], {"c3": 9})
line = main.cmd_digest(CFG, s, 7, dry_run=False, new_only=True)
assert len(sent) == n and "1 repost of emailed jobs left out" in line, line
assert s.unnotified(0, require_scored=True) == [], "reposts are settled, not weighed again"

# the same title in another city is another job
crawl(s, [job("c4", "Software Engineer - AI", "Barclays", "Chennai")], {"c4": 9})
main.cmd_digest(CFG, s, 7, dry_run=False, new_only=True)
assert titles(sent[-1]) == ["Software Engineer - AI"], "another location is a new job"

# every job ever emailed, across all the emails: none twice
everything = [t for text in sent for t in titles(text)]
assert len(everything) == len(set(everything)) + 1, "only the Chennai role shares a title"
print("latest-first email, never twice PASS")
