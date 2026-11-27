"""The RATs, from the database: each belongs to a course and has its RAT file,
answer key and sheet states (Sheets). Kept in memory and reloaded when a RAT or
its key changes.

    draft     the RAT exists, no sheets built yet
    printed   sheets built (answer key stored): scanning and review
    closed    scores are final; scan images and uploaded PDFs are deleted

A sheet id is unique across RATs (and courses), so a sheet always says which RAT
it is.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from ..key import AnswerKey
from ..layout import load_layout
from ..ratfile import Rat, RatFileError, load_rat, parse_rat
from .media import Media
from .sheets import Sheets
from .store import Row, Store


@dataclass
class RatView:
    row: Row                  # rats table: id, title, date, state, ...
    rat: Rat
    key: AnswerKey
    sheets: Sheets

    @property
    def id(self) -> str:
        return self.rat.id

    @property
    def course_id(self) -> str:
        return self.row["course_id"]

    @property
    def state(self) -> str:
        return self.row["state"]

    @property
    def layout(self) -> str:
        return self.key.layout


class Rats:
    def __init__(self, store: Store, media: Media, uploads_dir: Path):
        self.store, self.media, self.uploads_dir = store, media, uploads_dir
        self._lock = threading.Lock()
        self._cache: dict[str, RatView] = {}
        self._sheet_rat: dict[str, str] | None = None

    # ---- reading -----------------------------------------------------------
    def changed(self, rat_id: str | None = None) -> None:
        """Forget what is cached (after a RAT, its key or its state changed)."""
        with self._lock:
            if rat_id is None:
                self._cache.clear()
            else:
                self._cache.pop(rat_id, None)
            self._sheet_rat = None

    def get(self, rat_id: str) -> RatView | None:
        with self._lock:
            if rat_id in self._cache:
                return self._cache[rat_id]
        row = self.store.rat(rat_id)
        if row is None:
            return None
        rat = parse_rat(json.loads(row["data"]))
        key = self.store.answer_key(rat_id)
        view = RatView(row, rat, key, Sheets(rat, key, self.store, self.media))
        with self._lock:
            self._cache[rat_id] = view
        return view

    def all(self, course_id: str | None = None) -> list[RatView]:
        """Every RAT (of one course), newest first."""
        return [v for r in self.store.rats(course_id) if (v := self.get(r["id"]))]

    def of_sheet(self, sheet_id: str) -> RatView | None:
        with self._lock:
            if self._sheet_rat is None:
                self._sheet_rat = self.store.sheet_rats()
            rat_id = self._sheet_rat.get(sheet_id)
        return self.get(rat_id) if rat_id else None

    def lookup(self, sheet_id: str, course_id: str) -> tuple[list[int], str] | None:
        """For reading a page scanned for a course: (bubbles per row, layout) of a
        sheet of a printed RAT of that course. Other sheets count as unknown."""
        view = self.of_sheet(sheet_id)
        if view is None or view.state != "printed" or view.course_id != course_id:
            return None
        return view.sheets.option_counts(sheet_id), view.layout

    # ---- writing -----------------------------------------------------------
    def import_rat(self, rat: Rat, data: dict, course_id: str) -> None:
        """Add a RAT (from its file) to a course, or update one that has no sheets yet."""
        row = self.store.rat(rat.id)
        if row and row["course_id"] != course_id:
            raise RatFileError(f"there is already a RAT with the id {rat.id!r} in another course")
        if row and row["state"] != "draft":
            raise RatFileError(f"RAT {rat.id} already has sheets, so its file can't be replaced")
        m = re.match(r"\s*RAT\s*(\d+)", rat.title, re.I)
        self.store.save_rat(rat.id, course_id, rat.title, rat.date, data,
                            number=int(m.group(1)) if m else None)
        self.changed(rat.id)

    def import_key(self, key: AnswerKey, build_id: int | None = None, add: bool = False) -> None:
        """Store a RAT's answer key (and the students on it): the RAT is printed.
        With `add`, the key's sheets are added to the RAT's (late joiners)."""
        row = self.store.rat(key.rat_id)
        if row is None:
            raise RatFileError(f"answer key for RAT {key.rat_id!r}, which isn't in the site")
        if add:
            if row["state"] != "printed":
                raise RatFileError(f"RAT {key.rat_id} has no sheets to add to")
            self.store.save_key(key, build_id, add=True)
            self.changed(key.rat_id)
            return
        if self.store.rat_has_answers(key.rat_id):
            raise RatFileError(f"RAT {key.rat_id} already has scanned or entered answers, "
                               "so its sheets can't be replaced")
        load_layout(key.layout)                        # an unknown layout fails here
        known = self.store.enrollments(row["course_id"])
        new = [s.student for s in key.sheets if s.student.id not in known]
        self.store.save_students(row["course_id"], new)
        self.store.save_key(key, build_id)
        self.store.set_rat_state(key.rat_id, "printed")
        self.changed(key.rat_id)

    def course_of_file(self, rat: Rat) -> str:
        """The course a RAT file names (code and semester), added if it isn't there."""
        info = rat.course or {}
        code, semester = info.get("code") or "", info.get("semester") or ""
        cid = course_slug(code, semester)
        if self.store.course(cid) is None:
            self.store.add_course(cid, code or cid, semester, info.get("name") or "",
                                  info.get("institution") or "", info.get("programme") or "")
        return cid

    def import_files(self, rat_path: str | Path, key_path: str | Path) -> RatView:
        """A RAT file and the answer key built with its printed sheets (command line,
        tests), into the course the file names: imported unless that RAT already has
        this key."""
        rat = load_rat(rat_path)
        key = AnswerKey.load(key_path)
        if key.rat_id != rat.id:
            raise RatFileError(f"key is for RAT {key.rat_id!r}, RAT file is {rat.id!r}")
        existing = self.get(rat.id)
        if existing and {s.sheet_id for s in existing.key.sheets} == {s.sheet_id for s in key.sheets}:
            return existing
        self.import_rat(rat, json.loads(Path(rat_path).read_text(encoding="utf-8")), self.course_of_file(rat))
        self.import_key(key)
        return self.get(rat.id)

    def close(self, rat_id: str) -> None:
        """Scores are final: delete the RAT's scan images, and uploaded PDFs that hold
        nothing of an open RAT any more. Answers, readings and the change log stay."""
        sheets, pages = self.store.rat_images(rat_id)
        for sid in sheets:
            self.media.delete_sheet(sid)
        self.store.forget_images(sheets)
        for p in pages:
            if p["image"]:
                self.media.delete(p["image"])
        self.store.forget_page_images(p["id"] for p in pages)
        self.store.set_rat_state(rat_id, "closed")
        for upload_id in {p["upload_id"] for p in pages}:
            if not self.store.open_upload_rats(upload_id):
                (self.uploads_dir / f"{upload_id}.pdf").unlink(missing_ok=True)
        self.changed(rat_id)


def course_slug(code: str, semester: str) -> str:
    """A course's id and address: "TTM4100", "2027V" -> "ttm4100-2027v"."""
    return re.sub(r"[^a-z0-9]+", "-", f"{code} {semester}".lower()).strip("-") or "course"
