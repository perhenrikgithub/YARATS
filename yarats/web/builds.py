"""Building a RAT's sheets in the site: every active student of the course gets a
personal sheet (shuffled questions and options, a fresh sheet id), built with
pdflatex in a background thread. When the PDF is done, its answer key is stored
and the RAT counts as printed.

    all       every active student; replaces the RAT's sheets, so only while none
              of them has answers (old printouts stop scanning: new sheet ids)
    missing   students who joined after the sheets were built: their sheets are
              added, the others stay as they are

Files: data/builds/<build id>/sheets.tex and .pdf (the log too, when LaTeX fails).

    preview   one sample sheet ("Sample Student", the questions and options in the
              order written), built at once for the editor: does every formula
              compile, and how many pages does a sheet take? Kept as
              data/builds/preview/<rat id>.pdf; a LaTeX error is traced to its question.

A sheet longer than two pages is fine: each student's sheet starts on a new A4 sheet
(LaTeX adds a blank page after an odd one), so 3 pages print as 4, two A4 sheets.
Only the first page is scanned.

A RAT with a tRAT gets its team sheets in the same PDF, each team's sheet before its
students' sheets (a stack per team): one per team on those sheets, each with its QR
link (to `base_url`/t/...) and short code (trat.py), then the team's sheets with the
questions only, so the team shares two and two: half the team, rounded up, counting
the QR sheet (6 students: the QR sheet and 2 more). Building all again (after going
back to draft) replaces them, only while none has a scratch; building for students
without a sheet adds team sheets only for teams that had none.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
import threading
from collections import Counter
from pathlib import Path

from ..build_sheets import compile_pdf, copy_images, plan_sheet, render_document
from ..key import AnswerKey, KeyQuestion, KeySheet
from ..layout import load_layout
from ..ratfile import RatFileError, Student
from ..scan.pdf import page_count
from ..sheet_ids import new_sheet_id, qr_payload
from ..trat import plan_card, render_cards
from .store import Store
from .trat import digest, new_credentials, team_order


def length_text(pages: int) -> str:
    """How a sheet of `pages` pages is printed (two-sided, each starting on a new A4 sheet)."""
    sheets = (pages + 1) // 2
    if pages <= 1:
        return "1 page: one A4 sheet, the back is empty"
    if sheets == 1:
        return "2 pages: one A4 sheet, both sides"
    printed = sheets * 2
    return (f"{pages} pages" + (f", printed as {printed}" if printed != pages else "")
            + f": {sheets} A4 sheets per student")

log = logging.getLogger("yarats.builds")

def extra_sheets(team_size: int) -> int:
    """The question-only sheets a team gets besides its QR sheet: one sheet for every two
    students, rounded up, the QR sheet counted (1-2 students: none; 6: 2)."""
    return max(0, -(-team_size // 2) - 1)


class Builds:
    def __init__(self, rats, store: Store, folder: Path):
        self.rats, self.store, self.folder = rats, store, folder         # rats: rats.Rats
        self.images = folder.parent / "images"                          # data/images/<rat id>/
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

    def start(self, rat_id: str, user: int | None = None, missing: bool = False,
              base_url: str = "http://localhost:8000") -> int:
        """Check, then build in the background; returns the build id. The team sheets'
        QR codes link to `base_url` (where the students' phones reach the site)."""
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
                                   f"{layout}), so its sheets can only be built again all together")
        elif self.store.rat_has_answers(rat_id):
            raise RatFileError("this RAT has scanned or entered answers, so its sheets can't be built again")
        elif self.store.has_scratches(rat_id):
            raise RatFileError("teams have scratched on their tRAT cards, so the sheets can't be built again")
        if view.state == "closed":
            raise RatFileError("this RAT is closed")
        students = self.students(rat_id, missing)
        if not students:
            raise RatFileError("no students to build sheets for: add the course's roster first"
                               if not missing else "every student has a sheet")
        build_id = self.store.new_build(rat_id, layout, user)
        args = (build_id, rat_id, students, missing, base_url.rstrip("/"))
        t = threading.Thread(target=self._run, args=args,
                             name=f"yarats-build-{build_id}", daemon=True)
        self._threads[build_id] = t
        t.start()
        return build_id

    def teams(self, rat_id: str) -> list[str]:
        """The teams that get a team sheet: those printed on the RAT's sheets."""
        view = self.rats.get(rat_id)
        return sorted({s.student.team for s in view.key.sheets if s.student.team}, key=team_order)

    def _team_cards(self, view, sheets: list[KeySheet], missing: bool, base_url: str) -> tuple[list, list]:
        """The team sheets to print with `sheets`: (card, link, code) for the PDF and the
        rows to store. With `missing`, only for teams that have none yet."""
        have = {r["team"] for r in self.store.team_sheets(view.id)} if missing else set()
        size = Counter(s.student.team for s in sheets if s.student.team)
        cards, rows = [], []
        for team in sorted(set(size) - have, key=team_order):
            card = plan_card(view.rat, team)
            token, code = new_credentials()
            extra = extra_sheets(size[team])
            cards.append((card, f"{base_url}/t/{token}", code, extra))
            rows.append({"team": team, "token_hash": digest(token), "code_hash": digest(code),
                         "seed": str(card.seed), "questions": json.dumps(
                             [{"position": q.position, "question_id": q.question_id, "options": q.options}
                              for q in card.questions])})
        return cards, rows

    def preview(self, rat_id: str) -> dict:
        """Build one sample sheet now: {"ok": True, "pages", "length"} or {"ok": False,
        "error", "question" (its number, if the error is in one), "log"}."""
        view = self.rats.get(rat_id)
        rat = view.rat
        sid = new_sheet_id()
        sheet = KeySheet(sid, qr_payload(sid), Student("preview", "Sample Student", "", "0"), 0,
                         [KeyQuestion(pos, qid, [o.id for o in rat.questions[qid].options])
                          for pos, qid in enumerate(rat.irat_questions, 1)])
        out = self.folder / "preview"
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            tex = Path(tmp) / "sheet.tex"
            source = render_document(rat, [sheet])
            tex.write_text(source, encoding="utf-8")
            copy_images(rat, self.images / rat_id, Path(tmp))
            try:
                pdf = compile_pdf(tex)
            except RuntimeError as e:
                return {"ok": False, **_latex_error(str(e), source)}
            shutil.move(str(pdf), self.preview_pdf(rat_id))
        pages = page_count(self.preview_pdf(rat_id))
        return {"ok": True, "pages": pages, "length": length_text(pages)}

    def preview_pdf(self, rat_id: str) -> Path:
        return self.folder / "preview" / f"{rat_id}.pdf"

    def length(self, build_id: int) -> str:
        """How long the students' sheets in a finished build are. LaTeX warns for each
        sheet that needs more than one A4 sheet (yarats-irat.sty), so the log says
        how many do; the shuffled order can push only some of them over."""
        path, sheets = self.pdf(build_id), self.store.build_sheet_count(build_id)
        if path is None or not sheets:
            return ""
        log = path.with_suffix(".log")
        text = log.read_text(errors="replace") if log.is_file() else ""
        over = text.count("needs more than one")                  # the log may wrap the rest
        if not over:
            return "one A4 sheet per student"
        a4 = -(-page_count(path) // (2 * sheets))                  # ceil: A4 sheets per student
        if over >= sheets:
            return f"{max(a4, 2)} A4 sheets per student: print two-sided, keep each student's sheets together"
        return (f"{over} of {sheets} students' sheets run over one A4 sheet (their question order is "
                "longer): keep each student's sheets together")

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

    def _run(self, build_id: int, rat_id: str, students: list[Student], missing: bool, base_url: str) -> None:
        try:
            view = self.rats.get(rat_id)
            sheets = [plan_sheet(view.rat, s) for s in students]
            cards, rows = ([], []) if not view.row["has_trat"] else self._team_cards(view, sheets, missing,
                                                                                      base_url)
            out = self.folder / str(build_id)
            out.mkdir(parents=True, exist_ok=True)
            tex = out / "sheets.tex"
            where = base_url.split("://", 1)[-1] + "/t"
            tex.write_text(render_cards(view.rat, cards, where, sheets) if cards
                           else render_document(view.rat, sheets), encoding="utf-8")
            copy_images(view.rat, self.images / rat_id, out)
            pdf = compile_pdf(tex)
            self.rats.import_key(AnswerKey(rat_id, load_layout().version, sheets), build_id, add=missing)
            if rows or not missing:
                self.store.save_team_sheets(rat_id, build_id, rows, add=missing)
            self.store.finish_build(build_id, "done", pdf=str(pdf.relative_to(self.folder)))
        except Exception as e:                       # LaTeX errors, a key that can't be stored, ...
            log.exception("build %s of %s failed", build_id, rat_id)
            self.store.finish_build(build_id, "failed", error=str(e)[-2000:])


def _latex_error(message: str, source: str) -> dict:
    """The first "! ..." line of a LaTeX failure, and which question it is in (from the
    "l.<line>" LaTeX gives: the questions start at \\begin{iratquestion} in the source)."""
    lines = message.splitlines()
    error = next((ln[2:].strip() for ln in lines if ln.startswith("! ")), "LaTeX could not build the sheet")
    m = re.search(r"^l\.(\d+)", message, re.M)
    question = None
    if m:
        upto = source.splitlines()[:int(m.group(1))]
        question = sum(ln.lstrip().startswith(r"\begin{iratquestion}") for ln in upto) or None
    return {"error": error, "question": question, "log": "\n".join(lines[-12:])}
