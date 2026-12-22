"""Courses: their icons, how a course ends (archived or deleted, a day after
asking), deleting a RAT (also a day after asking), what the home page says about
each, and the checklist that leads a new course's admins through setting it up
(Courses.setup).

A course ends in one of two ways, both asked for and then carried out END_AFTER
later, so a mistake can be undone (*Keep the course*) by a site admin or the
course's admin. Until then everyone on the course sees what will happen when.

    archive   the normal end of a semester (the course's admins, site admins).
              Its RATs stay, read-only, to be copied into a later course,
              with how the class answered each question (counts, no names:
              stats.snapshot); everything about its students goes: roster, sheets, scans,
              answers, scores, uploads, built PDFs. Its admins keep their role;
              its TAs come off it (an account left without a course is deleted).
    delete    everything goes (site admins), also an archived course.

A background timer carries them out (store.archive_course / delete_course) and
removes the files: scan images, uploaded PDFs and built sheets (and, deleting, the
questions' images). A course with an
upload still being read or sheets still being built waits for the next round.

A RAT whose sheets were built is deleted the same way: an admin asks
(`delete_rat_later`), the RAT page says when and offers *Keep the RAT*, and the timer
deletes it END_AFTER later (`delete_rat`: its sheets, builds, team sheets and images).
Its printed sheets stop scanning only then, so a mistake costs nothing for a day.
If sheets were scanned, marked or scratched meanwhile, it is kept instead (logged).
A draft (no sheets were ever built) is deleted at once.

The same timer deletes roster previews (data/tmp/roster-<token>.json: a roster
uploaded but not yet confirmed, students' names in it) after ROSTER_HOURS, so a
preview never confirmed doesn't keep students' data, also after their course ends.
"""
from __future__ import annotations

import logging
import shutil
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .media import Media
from .stats import snapshot
from .status import Status
from .store import Row, Store
from .workflow import stage

log = logging.getLogger("yarats.courses")

END_AFTER = timedelta(hours=24)
END_EVERY = 600               # seconds between looks for courses whose time has come
ACTIONS = ("archive", "delete")
ROSTER_HOURS = 1              # a roster preview not confirmed by then is deleted

# Font Awesome (solid) names offered for a course, with what they show; the first is the default.
ICONS = {
    "book": "Book", "graduation-cap": "Graduation cap", "network-wired": "Network", "globe": "Globe",
    "wifi": "Wireless", "server": "Server", "cloud": "Cloud", "database": "Database", "code": "Code",
    "laptop-code": "Laptop", "microchip": "Microchip", "robot": "Robot", "shield-halved": "Shield",
    "lock": "Lock", "calculator": "Calculator", "square-root-variable": "Math", "chart-line": "Chart",
    "flask": "Flask", "atom": "Atom", "brain": "Brain",
}
DEFAULT_ICON = "book"


def pending_roster(data: Path, token: str) -> Path | None:
    """Where a roster preview waits to be confirmed; None for a token that can't be one."""
    if not token or not token.replace("-", "").replace("_", "").isalnum() or not token.isascii():
        return None
    return data / "tmp" / f"roster-{token}.json"


def drop_rosters(data: Path, owner: str) -> None:
    """Delete the earlier previews of one person and course (their tokens start with `owner`):
    each has one waiting at a time."""
    for f in (data / "tmp").glob(f"roster-{owner}-*.json"):
        f.unlink(missing_ok=True)


def sweep_rosters(data: Path, older_than: float = ROSTER_HOURS * 3600) -> int:
    """Delete roster previews older than `older_than` seconds; returns how many."""
    cutoff, n = time.time() - older_than, 0
    for f in (data / "tmp").glob("roster-*.json"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                n += 1
        except FileNotFoundError:                    # confirmed meanwhile
            pass
    return n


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

    # ---- deleting a RAT ----------------------------------------------------------------
    def delete_rat_later(self, rat_id: str, user: int | None = None) -> str:
        """Ask for a RAT to be deleted END_AFTER from now; returns when (UTC, ISO)."""
        at = (datetime.now(timezone.utc) + END_AFTER).isoformat(timespec="seconds")
        self.store.set_rat_delete(rat_id, at, user)
        return at

    def keep_rat(self, rat_id: str, user: int | None = None) -> None:
        self.store.set_rat_delete(rat_id, None, user)

    def delete_rat(self, rat_id: str, user: int | None = None) -> bool:
        """Delete a RAT now: its built sheets (only if none is scanned, marked or
        scratched: else it is kept, and False), builds, team sheets, its question
        images and preview. The audit log says which it was: a draft, or how many
        built sheets went with it."""
        row = self.store.rat(rat_id)
        if row is None:
            return False
        sheets = len(self.store.answer_key(rat_id).sheets)
        builds = []
        if row["state"] != "draft":
            try:
                builds = self.store.discard_sheets(rat_id)
            except ValueError:
                self.store.set_rat_delete(rat_id, None, None)
                self.store.note("rat", rat_id, "kept: its sheets were scanned, marked or scratched "
                                               "before it was to be deleted")
                return False
        asked = " a day after asking:" if row["delete_at"] else ":"
        note = (f"deleted{asked} its {sheets} built sheet{'s' if sheets != 1 else ''} thrown away"
                if sheets else "deleted (a draft)")
        for build_id in builds + self.store.delete_rat(rat_id, user, note):
            shutil.rmtree(self.builds_dir / str(build_id), ignore_errors=True)
        shutil.rmtree(self.builds_dir.parent / "images" / rat_id, ignore_errors=True)
        (self.builds_dir / "preview" / f"{rat_id}.pdf").unlink(missing_ok=True)
        return True

    def run_due_rats(self) -> list[str]:
        """Delete the RATs whose time has come (not while their sheets are being built);
        returns their ids."""
        done = []
        for row in self.store.rats_due():
            if any(b["state"] == "building" for b in self.store.builds(row["id"])):
                continue                                    # next round
            if self.delete_rat(row["id"]):
                log.info("RAT %s deleted", row["id"])
                done.append(row["id"])
        return done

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
            if action == "archive":                         # its RATs, their images and results stay
                self.store.archive_course(cid, {v.id: snapshot(v) for v in self.rats.all(cid)
                                                 if v.state in ("printed", "closed")})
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
        """Run what is due now (courses to end, RATs to delete, old roster previews), then every
        END_EVERY seconds (in a daemon thread)."""
        try:
            self.run_due()
        except Exception:                                   # keep the timer going
            log.exception("archiving or deleting courses failed")
        try:
            self.run_due_rats()
        except Exception:
            log.exception("deleting RATs failed")
        try:
            sweep_rosters(self.uploads_dir.parent)
        except OSError:
            log.exception("deleting old roster previews failed")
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

    def setup(self, course_id: str) -> list[dict] | None:
        """The steps of setting up a new course, for its admins' course page: the roster
        (needed for sheets), TAs (optional) and the first RAT. None once the course has a
        roster and a RAT: it is set up, and TAs can still be added under Staff."""
        students = [e for e in self.store.enrollments(course_id).values() if e["active"]]
        tas = sum(1 for s in self.store.staff(course_id) if s["role"] == "ta")
        rats = len(self.rats.all(course_id))
        if students and rats:
            return None
        teams = len({e["team"] for e in students if e["team"]})
        steps = [
            {"key": "roster", "title": "Add the roster", "done": bool(students),
             "detail": (f"{len(students)} student{'s' if len(students) != 1 else ''} in {teams} "
                        f"team{'s' if teams != 1 else ''}") if students
             else "Required. Add them", "here": not students},
            {"key": "staff", "title": "Add TAs", "done": bool(tas),
             "detail": f"{tas} TA{'s' if tas != 1 else ''}" if tas
             else "Optional. Add them", "here": not tas},
            {"key": "rat", "title": "Make the first RAT", "done": bool(rats),
             "detail": "Write it in the editor, copy it or import it."},
        ]
        current = next((s for s in steps if not s["done"] and s["key"] != "staff"), None)
        for s in steps:
            s["state"] = "done" if s["done"] else "current" if s is current else "todo"
        return steps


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
        out.update(headline=stage(store, view, [])["headline"], order=(3, when or date.max))
        return out
    states = view.sheets.states()
    out["headline"] = stage(store, view, states)["headline"]
    total = len(states)
    count = {s: sum(st["status"] == s.value for st in states) for s in Status}
    unreadable = sum(1 for p in store.pages(outcome="unreadable", rat_id=view.id, course_id=view.course_id)
                     if not p["assigned"])
    out["progress"] = (count[Status.DONE], total)
    if total and count[Status.DONE] == total:
        out["order"] = (2, when or date.max)
    elif count[Status.NOT_SCANNED] == total:
        out["order"] = (1, when or date.max)
    else:
        out["order"] = (0, when or date.max)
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
