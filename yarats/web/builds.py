"""Building a RAT's sheets in the site: every active student of the course gets a
personal sheet (shuffled questions and options, a fresh sheet id), built with
pdflatex in a background thread. When the PDF is done, its answer key is stored
and the RAT counts as printed.

    all       every active student; replaces the RAT's sheets, so only while none
              of them has answers (old printouts stop scanning: new sheet ids)
    missing   students who joined after the sheets were built: their sheets are
              added, the others stay as they are

Files: data/builds/<build id>/sheets.tex and .pdf (the log too, when LaTeX fails).
"""
from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from ..build_sheets import compile_pdf, plan_sheet, render_document
from ..key import AnswerKey
from ..layout import load_layout
from ..ratfile import RatFileError, Student
from .store import Store

log = logging.getLogger("yarats.builds")


class Builds:
    def __init__(self, rats, store: Store, folder: Path):
        self.rats, self.store, self.folder = rats, store, folder         # rats: rats.Rats
        folder.mkdir(parents=True, exist_ok=True)
        store.fail_unfinished_builds()
        self._threads: dict[int, threading.Thread] = {}

    def students(self, rat_id: str, missing: bool = False) -> list[Student]:
        """Who would get a sheet: the course's active students (with `missing`, only
        those without a sheet for this RAT), by team and name."""
        view = self.rats.get(rat_id)
        enrolled = self.store.enrollments(view.course_id)
        have = {s.student.id for s in view.key.sheets}
        out = [Student(r["id"], r["name"], r["login"], r["team"]) for r in enrolled.values()
               if r["active"] and not (missing and r["id"] in have)]
        return sorted(out, key=lambda s: (s.team_sort_key, s.name))

    def start(self, rat_id: str, user: int | None = None, missing: bool = False) -> int:
        """Check, then build in the background; returns the build id."""
        view = self.rats.get(rat_id)
        if not shutil.which("pdflatex"):
            raise RatFileError("pdflatex is not installed on the server")
        if any(b["state"] == "building" for b in self.store.builds(rat_id)):
            raise RatFileError("a build of this RAT is already running")
        layout = load_layout().version
        if missing:
            if view.state != "printed":
                raise RatFileError("build the RAT's sheets first")
            if view.layout != layout:
                raise RatFileError(f"the sheet layout changed since this RAT was printed ({view.layout} -> "
                                   f"{layout}); its sheets can only be built again all together")
        elif self.store.rat_has_answers(rat_id):
            raise RatFileError("this RAT has scanned or entered answers; its sheets can't be built again")
        if view.state == "closed":
            raise RatFileError("this RAT is closed")
        students = self.students(rat_id, missing)
        if not students:
            raise RatFileError("no students to build sheets for: add the course's roster first"
                               if not missing else "every student has a sheet")
        build_id = self.store.new_build(rat_id, layout, user)
        t = threading.Thread(target=self._run, args=(build_id, rat_id, students, missing),
                             name=f"yarats-build-{build_id}", daemon=True)
        self._threads[build_id] = t
        t.start()
        return build_id

    def wait(self, build_id: int, timeout: float = 120) -> str:
        """Block until a build ends (tests, scripts); returns its state."""
        t = self._threads.get(build_id)
        if t:
            t.join(timeout)
        return self.store.build(build_id)["state"]

    def pdf(self, build_id: int) -> Path | None:
        b = self.store.build(build_id)
        if b is None or not b["pdf"]:
            return None
        path = self.folder / b["pdf"]
        return path if path.is_file() else None

    def _run(self, build_id: int, rat_id: str, students: list[Student], missing: bool) -> None:
        try:
            view = self.rats.get(rat_id)
            sheets = [plan_sheet(view.rat, s) for s in students]
            out = self.folder / str(build_id)
            out.mkdir(parents=True, exist_ok=True)
            tex = out / "sheets.tex"
            tex.write_text(render_document(view.rat, sheets), encoding="utf-8")
            pdf = compile_pdf(tex)
            self.rats.import_key(AnswerKey(rat_id, load_layout().version, sheets), build_id, add=missing)
            self.store.finish_build(build_id, "done", pdf=str(pdf.relative_to(self.folder)))
        except Exception as e:                       # LaTeX errors, a key that can't be stored, ...
            log.exception("build %s of %s failed", build_id, rat_id)
            self.store.finish_build(build_id, "failed", error=str(e)[-2000:])
