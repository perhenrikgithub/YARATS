"""The RATs, from the database: each belongs to a course and has its RAT file,
answer key and sheet states (Sheets). Read fresh on every call (about 2 ms for a
class of 100): there is no cache to fall behind a change.

    draft     the RAT exists, no sheets built yet
    printed   sheets built (answer key stored): scanning and review
    closed    scores are final; scan images and uploaded PDFs are deleted

A sheet id is unique across RATs (and courses), so a sheet always says which RAT
it is. Lists of RATs go by number (by_number): RAT 1, RAT 2, ..., those without one last.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..key import AnswerKey
from ..layout import load_layout
from ..ratfile import Rat, RatFileError, load_rat, parse_rat
from ..ratmd import split_title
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

    # ---- reading -----------------------------------------------------------
    def get(self, rat_id: str, with_key: bool = True) -> RatView | None:
        """A RAT; without its answer key (no sheets) when `with_key` is False: the tRAT's
        phones need only the questions, and ask every few seconds (so neither are its
        text's warnings checked)."""
        row = self.store.rat(rat_id)
        if row is None:
            return None
        rat = parse_rat(json.loads(row["data"]), text_checks=with_key)
        key = self.store.answer_key(rat_id) if with_key else AnswerKey(rat_id)
        return RatView(row, rat, key, Sheets(rat, key, self.store, self.media))

    def all(self, course_id: str | None = None) -> list[RatView]:
        """Every RAT (of one course), by number (by_number)."""
        return sorted((v for r in self.store.rats(course_id) if (v := self.get(r["id"]))), key=by_number)

    def of_sheet(self, sheet_id: str) -> RatView | None:
        rat_id = self.store.rat_of_sheet(sheet_id)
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

    def close(self, rat_id: str, user: int | None = None) -> None:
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
        self.store.set_rat_state(rat_id, "closed", user)
        if self.store.rat(rat_id)["trat_state"] == "open":
            self.store.set_trat_state(rat_id, "closed", user)
        for upload_id in {p["upload_id"] for p in pages}:
            if not self.store.open_upload_rats(upload_id):
                (self.uploads_dir / f"{upload_id}.pdf").unlink(missing_ok=True)


def rat_number(view: RatView) -> int | None:
    """The RAT's number: its own, or the one in its title ("RAT 3 · ..."), or None."""
    return view.row["number"] or split_title(view.rat.title)[0]


def by_number(view: RatView) -> tuple:
    """Sort key: by number, those without one last (then by title; the same title:
    newest first, as the store gives them)."""
    n = rat_number(view)
    return n is None, n or 0, view.rat.title


def course_slug(code: str, semester: str) -> str:
    """A course's id and address: "TTM4100", "2027V" -> "ttm4100-2027v"."""
    return re.sub(r"[^a-z0-9]+", "-", f"{code} {semester}".lower()).strip("-") or "course"
