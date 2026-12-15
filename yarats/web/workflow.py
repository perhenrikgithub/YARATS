"""Where a RAT is, step by step: the timeline on its page, and on the course page a
status badge.

    questions   write it; decide whether it has a tRAT           (the RAT is a draft)
    finalize    the draft finalised: its sheets built, the students' and the teams'
                (state "printed"); the questions are locked
    print       the PDF downloaded (and so printed); who downloaded it, and when
    class       the iRAT on paper, then the tRAT on the teams' phones
    scan        every iRAT sheet scanned and uploaded (or the student given 0)
    review      every sheet finished: the flagged ones reviewed
    close       the scores final: the RAT closed (by an admin or a TA)

A step is done, current (the first one not done) or to do. In class, the iRAT has
nothing to show in the site; with a tRAT the step is done when it is closed (or
cancelled), without one when scanning has begun.
"""
from __future__ import annotations

from datetime import date

from .rats import RatView
from .status import Status
from .store import Store

STEPS = (("questions", "Questions"), ("finalize", "Finalise"), ("print", "Print"), ("class", "In class"),
         ("scan", "Scan"), ("review", "Review"), ("close", "Close"))


def stage(store: Store, view: RatView, states: list[dict] | None = None) -> dict:
    """{"steps": [{key, title, detail, state (done, current, todo)}], "current" (a key, or
    None once closed), "headline" (text, badge style, icon), "downloads", "scanning" (a
    sheet scanned or marked), "closable" (None, or why it can't be closed yet)}."""
    row, rid = view.row, view.id
    built, closed = view.state in ("printed", "closed"), view.state == "closed"
    building = any(b["state"] == "building" for b in store.builds(rid))
    downloads = store.downloads(rid) if built else []
    states = (view.sheets.states() if states is None else states) if built else []
    total = len(states)
    finished = sum(st["status"] == Status.DONE.value for st in states)
    waiting = sum(st["status"] == Status.NOT_SCANNED.value for st in states)
    started = waiting < total
    has_trat, trat = row["has_trat"], row["trat_state"]
    n = len(view.rat.irat_questions)

    trat_done = trat in ("closed", "cancelled") or not store.team_sheets(rid)
    done = {"questions": built or building, "finalize": built, "print": bool(downloads) or closed,
            "class": closed or (built and (trat_done if has_trat else started)),
            "scan": closed or (total > 0 and not waiting),
            "review": closed or (total > 0 and finished == total),
            "close": closed}
    last = downloads[0] if downloads else None
    detail = {
        "questions": f"{n} question{'s' if n != 1 else ''} · {'with a tRAT' if has_trat else 'no tRAT'}",
        "finalize": "Building the sheets…" if building else
                    "Questions locked, sheets built" if built else "Lock the questions, build the sheets",
        "print": f"Downloaded by {last['name'] or 'someone'}" if last else "Download the PDF and print it",
        "class": ("The iRAT on paper, then the tRAT: " + {None: "not opened yet", "open": "open now",
                                                          "closed": "closed", "cancelled": "cancelled"}[trat]
                  if has_trat else "The iRAT on paper"),
        "scan": f"{total - waiting} of {total} sheets in" if built else "Upload the scanned iRAT sheets",
        "review": f"{finished} of {total} sheets finished" if built else "Check the flagged sheets",
        "close": "Closed: the scores are final" if closed else "When the scores are final",
    }
    current = next((k for k, _t in STEPS if not done[k]), None)
    steps = [{"key": k, "title": t, "detail": detail[k],
              "state": "done" if done[k] else ("current" if k == current else "todo")} for k, t in STEPS]
    closable = ("Closed already" if closed
                else "Build and print the sheets first" if not built
                else "The tRAT is still open: close it first" if has_trat and trat == "open"
                else "The tRAT hasn't been held: hold it or cancel it first" if has_trat and not trat_done
                else f"{total - finished} of {total} sheets aren't finished yet" if finished < total
                else None)
    return {"steps": steps, "current": current, "downloads": downloads, "scanning": started,
            "headline": _headline(current, view, building, trat), "closable": closable}


def _headline(current: str | None, view: RatView, building: bool, trat: str | None) -> tuple[str, str, str]:
    if view.row["delete_at"]:
        from .courses import local_time  # courses imports this module
        return f"Deleted {local_time(view.row['delete_at'])}", "warn", "trash-can"
    if current == "questions":
        return "Draft", "muted", "pen"
    if current == "finalize":
        return "Building the sheets…", "info", "hourglass-half"
    if current == "print":
        return "Ready to print", "info", "print"
    if current == "class":
        if trat == "open":
            return "tRAT open", "ok", "people-group"
        when = _date(view.rat.date)
        if when and when > date.today():
            return "Printed: coming up", "info", "clock"
        return "Printed: ready for class", "info", "chalkboard-user"
    if current == "scan":
        return "Scanning", "info", "upload"
    if current == "review":
        return "Reviewing", "warn", "magnifying-glass"
    if current == "close":
        return "Ready to close", "ok", "circle-check"
    return "Closed", "muted", "lock"


def _date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None
