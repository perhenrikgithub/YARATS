"""Where a RAT is, step by step: the steps on its page, and on the course page a
headline and the next thing to do.

    questions   write it; decide whether it has a tRAT           (the RAT is a draft)
    build       its sheets built: the students', then the teams'  (state "printed")
    print       the PDF downloaded (and so printed); who downloaded it, and when
    class       the iRAT on paper, then the tRAT on the teams' phones
    scan        the iRAT sheets scanned, uploaded and reviewed
    close       the scores final: the RAT closed

A step is done, current (the first one not done) or to do. In class, the iRAT has
nothing to show in the site; with a tRAT the step is done when it is closed (or
cancelled), without one when scanning has begun.
"""
from __future__ import annotations

from datetime import date

from .rats import RatView
from .status import Status
from .store import Store

STEPS = (("questions", "Questions"), ("build", "Build"), ("print", "Print"), ("class", "In class"),
         ("scan", "Scan"), ("close", "Close"))


def stage(store: Store, view: RatView, states: list[dict] | None = None) -> dict:
    """{"steps": [{key, title, detail, state (done, current, todo)}], "current" (a key, or
    None once closed), "headline" (text, badge style, icon), "next" (label, link), "downloads"}."""
    row, rid = view.row, view.id
    built, closed = view.state in ("printed", "closed"), view.state == "closed"
    building = any(b["state"] == "building" for b in store.builds(rid))
    downloads = store.downloads(rid) if built else []
    states = (view.sheets.states() if states is None else states) if built else []
    total = len(states)
    finished = sum(st["status"] == Status.DONE.value for st in states)
    started = any(st["status"] != Status.NOT_SCANNED.value for st in states)
    has_trat, trat = row["has_trat"], row["trat_state"]
    n = len(view.rat.irat_questions)

    done = {"questions": built or building, "build": built, "print": bool(downloads) or closed,
            "class": closed or (trat in ("closed", "cancelled") if has_trat else started),
            "scan": closed or (total > 0 and finished == total), "close": closed}
    last = downloads[0] if downloads else None
    detail = {
        "questions": f"{n} question{'s' if n != 1 else ''} · {'with a tRAT' if has_trat else 'no tRAT'}",
        "build": "Building…" if building else
                 ("A sheet per student" + (", then one per team" if has_trat else "")),
        "print": f"Downloaded by {last['name'] or 'someone'}" if last else "Download the PDF and print it",
        "class": ("The iRAT on paper, then the tRAT: " + {None: "not opened yet", "open": "open now",
                                                          "closed": "closed", "cancelled": "cancelled"}[trat]
                  if has_trat else "The iRAT on paper"),
        "scan": f"{finished} of {total} sheets finished" if built else "Upload the scanned iRAT sheets",
        "close": "Closed: the scores are final" if closed else "When the scores are final",
    }
    current = next((k for k, _t in STEPS if not done[k]), None)
    steps = [{"key": k, "title": t, "detail": detail[k],
              "state": "done" if done[k] else ("current" if k == current else "todo")} for k, t in STEPS]
    return {"steps": steps, "current": current, "downloads": downloads,
            "headline": _headline(current, view, building, trat), "next": _next(current, view, trat)}


def _headline(current: str | None, view: RatView, building: bool, trat: str | None) -> tuple[str, str, str]:
    if current == "questions":
        return "Draft", "muted", "pen"
    if current == "build":
        return "Building the sheets…", "info", "hourglass-half"
    if current == "print":
        return "Built: download and print", "info", "print"
    if current == "class":
        if trat == "open":
            return "tRAT open", "ok", "people-group"
        when = _date(view.rat.date)
        if when and when > date.today():
            return "Printed: coming up", "info", "clock"
        return "Printed: ready for class", "info", "chalkboard-user"
    if current == "scan":
        return "Scanning", "info", "upload"
    if current == "close":
        return "All sheets finished", "ok", "circle-check"
    return "Closed", "muted", "lock"


def _next(current: str | None, view: RatView, trat: str | None) -> tuple[str, str]:
    rid = view.id
    return {
        "questions": ("Questions", f"/rats/{rid}/edit"),
        "build": ("Sheets", f"/rats/{rid}#sheets"),
        "print": ("Download and print", f"/rats/{rid}#sheets"),
        "class": (("tRAT live view", f"/rats/{rid}/trat") if trat == "open"
                  else ("Run the tRAT", f"/rats/{rid}#trat") if view.row["has_trat"]
                  else ("Upload scans", f"/rats/{rid}#scan")),
        "scan": ("Upload and review", f"/rats/{rid}#scan"),
        "close": ("Scores and closing", f"/rats/{rid}#close"),
    }.get(current, ("Open", f"/rats/{rid}"))


def _date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None
