"""Courses: their icons, how a course ends (archived or deleted, a day after
asking), and what the home page says about each.

A course ends in one of two ways, both asked for and then carried out END_AFTER
later, so a mistake can be undone (*Keep the course*) by a site admin or the
course's admin. Until then everyone on the course sees what will happen when.

    archive   the normal end of a semester (the course's admins, site admins).
              Its RATs stay, read-only, to be copied into a later course;
              everything about its students goes: roster, sheets, scans,
              answers, scores, uploads, built PDFs. Staff keep their roles.
    delete    everything goes (site admins), also an archived course.

A background timer carries them out (store.archive_course / delete_course) and
removes the files: scan images, uploaded PDFs and built sheets (and, deleting, the
questions' images). A course with an
upload still being read or sheets still being built waits for the next round.
"""
from __future__ import annotations

import logging
import shutil
import threading
from datetime import date, datetime, timedelta, timezone

from .media import Media
from .status import Status
from .store import Row, Store

log = logging.getLogger("yarats.courses")

END_AFTER = timedelta(hours=24)
END_EVERY = 600               # seconds between looks for courses whose time has come
ACTIONS = ("archive", "delete")

# Font Awesome (solid) names offered for a course, with what they show; the first is the default.
ICONS = {
    "book": "Book", "graduation-cap": "Graduation cap", "network-wired": "Network", "globe": "Globe",
    "wifi": "Wireless", "server": "Server", "cloud": "Cloud", "database": "Database", "code": "Code",
    "laptop-code": "Laptop", "microchip": "Microchip", "robot": "Robot", "shield-halved": "Shield",
    "lock": "Lock", "calculator": "Calculator", "square-root-variable": "Math", "chart-line": "Chart",
    "flask": "Flask", "atom": "Atom", "brain": "Brain",
}
DEFAULT_ICON = "book"


def icon_of(course: Row) -> str:
    return course["icon"] if course["icon"] in ICONS else DEFAULT_ICON


class Courses:
    def __init__(self, store: Store, rats, media: Media, uploads_dir, builds_dir):
        self.store, self.rats, self.media = store, rats, media           # rats: rats.Rats
        self.uploads_dir, self.builds_dir = uploads_dir, builds_dir
        self._timer: threading.Timer | None = None

    # ---- archiving and deleting ------------------------------------------------
    def schedule(self, course_id: str, action: str, user: int | None = None) -> str:
        """Ask for a course to be archived or deleted; returns when (UTC, ISO)."""
        if action not in ACTIONS:
            raise ValueError(action)
        at = (datetime.now(timezone.utc) + END_AFTER).isoformat(timespec="seconds")
        self.store.update_course(course_id, user, end_action=action, end_at=at)
        return at

    def keep(self, course_id: str, user: int | None = None) -> None:
        self.store.update_course(course_id, user, end_action=None, end_at=None)

    def run_due(self) -> list[tuple[str, str]]:
        """Archive or delete the courses whose time has come; returns (id, action)."""
        done = []
        for course in self.store.courses_due():
            cid, action = course["id"], course["end_action"]
            reading = any(u["state"] == "reading" for u in self.store.uploads([cid]))
            building = any(b["state"] == "building"
                           for r in self.store.rats(cid) for b in self.store.builds(r["id"]))
            if reading or building:
                continue                                    # busy: next round
            files = self.store.course_files(cid)
            if action == "archive":
                self.store.archive_course(cid)                  # its RATs, and their images, stay
            else:
                rat_ids = [r["id"] for r in self.store.rats(cid)]
                self.store.delete_course(cid)
                for rid in rat_ids:
                    shutil.rmtree(self.builds_dir.parent / "images" / rid, ignore_errors=True)
            for sid in files["sheets"]:
                self.media.delete_sheet(sid)
            for prefix in files["pages"]:
                self.media.delete(prefix)
            for uid in files["uploads"]:
                (self.uploads_dir / f"{uid}.pdf").unlink(missing_ok=True)
            for bid in files["builds"]:
                shutil.rmtree(self.builds_dir / str(bid), ignore_errors=True)
            log.info("course %s: %s done", cid, action)
            done.append((cid, action))
        return done

    def start_timer(self) -> None:
        """Run what is due now, then every END_EVERY seconds (in a daemon thread)."""
        try:
            self.run_due()
        except Exception:                                   # keep the timer going
            log.exception("archiving or deleting courses failed")
        self._timer = threading.Timer(END_EVERY, self.start_timer)
        self._timer.daemon = True
        self._timer.start()

    # ---- the home page ----------------------------------------------------------
    def card(self, course: Row) -> dict:
        """What a course's card on the home page shows: its open RATs, each with what
        is left to do, the number of students and of closed RATs."""
        cid = course["id"]
        views = self.rats.all(cid)
        rats = [_rat_status(self.store, v) for v in views if v.state not in ("closed", "archived")]
        rats.sort(key=lambda r: r["order"])
        students = sum(1 for e in self.store.enrollments(cid).values() if e["active"])
        return {"course": course, "icon": icon_of(course), "rats": rats, "students": students,
                "closed": sum(v.state == "closed" for v in views), "all_rats": len(views),
                "ending": ending(course)}


def ending(course: Row) -> dict | None:
    """What will happen to a course, and when: {"action", "verb", "when"}, or None."""
    if not course["end_at"]:
        return None
    return {"action": course["end_action"], "when": local_time(course["end_at"]),
            "verb": "archived" if course["end_action"] == "archive" else "deleted"}


def _rat_status(store: Store, view) -> dict:
    """One RAT on a course card: a headline (text, badge style, icon) and chips with
    counts, plus how far it is (finished of expected)."""
    when = _date(view.rat.date)
    out = {"id": view.id, "title": view.rat.title, "chips": [], "progress": None,
           "when": f"{when.day} {when:%b %Y}" if when else ""}
    if view.state == "draft":
        building = any(b["state"] == "building" for b in store.builds(view.id))
        out.update(headline=("Building sheets…", "info", "hourglass-half") if building
                   else ("No sheets yet", "muted", "file-pdf"), order=(3, when or date.max))
        return out
    states = view.sheets.states()
    total = len(states)
    count = {s: sum(st["status"] == s.value for st in states) for s in Status}
    unreadable = sum(1 for p in store.pages(outcome="unreadable", rat_id=view.id, course_id=view.course_id)
                     if not p["assigned"])
    out["progress"] = (count[Status.DONE], total)
    if total and count[Status.DONE] == total:
        out.update(headline=("All sheets finished", "ok", "circle-check"), order=(2, when or date.max))
    elif count[Status.NOT_SCANNED] == total:
        upcoming = when is not None and when >= date.today()
        out.update(headline=("Coming up", "info", "clock") if upcoming
                   else ("Not scanned yet", "muted", "print"), order=(1, when or date.max))
    else:
        out.update(headline=("Scanning", "info", "upload"), order=(0, when or date.max))
    chips = [(count[Status.NEEDS_TA], "flagged", "warn", "triangle-exclamation"),
             (count[Status.TO_ACCEPT], "waiting to be accepted", "info", "circle-check"),
             (unreadable, "couldn't be read", "warn", "circle-question")]
    if count[Status.NOT_SCANNED] not in (0, total):
        chips.append((count[Status.NOT_SCANNED], "not scanned", "muted", "print"))
    out["chips"] = [{"n": n, "text": text, "style": style, "icon": icon}
                    for n, text, style, icon in chips if n]
    return out


def _date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def local_time(iso: str) -> str:
    """A stored UTC time as the server's local time: "Fri 27 Nov at 14:05"."""
    t = datetime.fromisoformat(iso).astimezone()
    return f"{t:%a} {t.day} {t:%b} at {t:%H:%M}"
