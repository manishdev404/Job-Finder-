"""The experience gate's log: every new posting it let in or kept out, and why.

    logs/experience-gate.log, next to the database, one line per decision:

    2026-12-16 09:14:02  REJECT over-experience | asks 5 yrs, limit 1 | empower | Developer Software
        | whole posting: "5 to 7 of years of experience in software development..." | https://...
    2026-12-16 09:14:02  REJECT unverified      | posting unreadable (34 chars): HTTPError 403 | ...
    2026-12-16 09:14:02  PASS                   | asks 1 yr, limit 1 | ... | requirements: "1-3 years..."
    2026-12-16 09:14:02  PASS                   | none stated in a read posting (4120 chars) | ...
    2026-12-16 09:14:09  SCAN                   | new 412 · entered 300 · over-experience 90 · unverified 22

(each entry is one line in the file; wrapped here to fit.) A job already
listed that a rule change now catches is logged as REJECT with "(listed)".
Rotated at 5 MB, five old files kept. `grep REJECT logs/experience-gate.log`
shows what was kept out; `grep PASS` what got in and on what evidence.
"""
from __future__ import annotations

import logging
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .experience import Check

FILE = "experience-gate.log"
_lock = threading.Lock()
_loggers: dict[Path, logging.Logger] = {}


def path_for(db_path: str | Path | None) -> Path | None:
    """The log beside a database file; None for an in-memory database."""
    if not db_path or str(db_path) == ":memory:":
        return None
    return Path(db_path).resolve().parent / "logs" / FILE


def _logger(path: Path) -> logging.Logger:
    with _lock:
        if path not in _loggers:
            path.parent.mkdir(parents=True, exist_ok=True)
            log = logging.getLogger(f"jobradar.experience_gate.{len(_loggers)}")
            log.setLevel(logging.INFO)
            log.propagate = False
            handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
            log.addHandler(handler)
            _loggers[path] = log
        return _loggers[path]


def _clean(s: str) -> str:
    return " ".join((s or "").replace("|", "/").split())


def _yrs(n: int) -> str:
    return f"{n} yr" if n == 1 else f"{n} yrs"


def line(job: dict, c: Check, max_years: int | None, read_error: str = "",
         listed: bool = False) -> str:
    """One decision, as the log prints it."""
    if c.decision == "over":
        head = "REJECT over-experience" + (" (listed)" if listed else "")
        why = f"asks {_yrs(c.years)}, limit {max_years}"
    elif c.decision == "unverified":
        head = "REJECT unverified"
        why = f"posting unreadable ({c.chars} chars)" + (f": {_clean(read_error)[:120]}" if read_error else "")
    elif c.years is not None:
        head, why = "PASS", f"asks {_yrs(c.years)}, limit {max_years}"
    else:
        head, why = "PASS", f"none stated in a read posting ({c.chars} chars)"
    parts = [f"{head:<22}", why, _clean(job.get("company", ""))[:60], _clean(job.get("title", ""))[:100]]
    if c.evidence:
        parts.append(f'{c.via}: "{_clean(c.evidence)}"')
    parts.append(job.get("url") or "")
    return " | ".join(parts)


def record(db_path, job: dict, c: Check, max_years: int | None, read_error: str = "",
           listed: bool = False) -> None:
    path = path_for(db_path)
    if path is not None:
        _logger(path).info(line(job, c, max_years, read_error, listed))


def summary(db_path, counts: dict) -> None:
    path = path_for(db_path)
    if path is not None and any(counts.values()):
        _logger(path).info(f"{'SCAN':<22} | " + " · ".join(f"{k} {v}" for k, v in counts.items()))
