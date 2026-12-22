"""Building a RAT's sheets in the site: every active student of the course gets a
personal sheet (shuffled questions and options, a fresh sheet id), built with
pdflatex in a background thread. When the PDF is done, its answer key is stored
and the RAT counts as printed.

    all       every active student; replaces the RAT's sheets, so only while none
              of them has answers (old printouts stop scanning: new sheet ids)
    missing   students who joined after the sheets were built: their sheets are
              added, the others stay as they are

Files: data/builds/<build id>/sheets.tex and .pdf (the log too, when LaTeX fails).
RUNNING builds run at once, whatever the course (the others wait their turn, shown as
building), at most COURSE_BUILDS of one course are asked for at a time, and a document
over MAX_TEX or taking too long is given up: one RAT must not take the server from the rest.
While pdflatex runs, `progress` says how many sheets (team sheets included) are done:
it writes a line after each one (build_sheets.SHEET_DONE). 300 sheets take minutes.

    preview   one sample sheet ("Sample Student", the questions and options in the
              order written), and with a tRAT a sample team sheet after it (its
              questions in the tRAT's order, a QR code that opens nothing), built at
              once for the editor: does every formula compile, and how many pages
              does each take? Kept as data/builds/preview/<rat id>.pdf; a LaTeX error
              is traced to its question.

Each sheet's QR holds its sheet id and its answer key (qrkey.py, "Y2"): if the
database is ever lost, the paper sheets can still be scored (recovery/recover.py).

A sheet longer than two pages is fine: each student's sheet starts on a new A4 sheet
(LaTeX adds a blank page after an odd one), so 3 pages print as 4, two A4 sheets.
Only the first page is scanned. A question never splits over two columns, so one taller
than a whole column can't be printed: a build measures every question first (too_long) and
stops, naming them; the preview shows them too.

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

from ..build_sheets import (
    TIMEOUT,
    compile_pdf,
    copy_images,
    document_parts,
    plan_sheet,
    render_document,
    render_sheet,
    sealer,
)
from ..key import AnswerKey, KeyQuestion, KeySheet
from ..layout import load_layout
from ..qrkey import qr_text
from ..ratfile import RatFileError, Student, merged_order
from ..ratmd import split_title
from ..scan.pdf import page_count
from ..sheet_ids import new_sheet_id, qr_payload
from ..trat import TeamCard, cards_parts, plan_card, render_card
from .limits import disk_full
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
RUNNING = 2                       # builds at once
COURSE_BUILDS = 3                 # builds of one course asked for and not done
MAX_TEX = 100 * 1000 * 1000       # bytes of LaTeX in one build (300 students: under 10 MB)
SHEET_SECONDS = 4                 # pdflatex's time per sheet, at most (usually about 0.4)


def too_long_text(numbers: list[int]) -> str:
    """What to tell an admin about questions that can't be printed whole."""
    one, listed = len(numbers) == 1, ", ".join(map(str, numbers[:-1]))
    which = f"Question {numbers[0]} is" if one else f"Questions {listed} and {numbers[-1]} are"
    return (f"{which} too long to print: a question has to fit in one column of a page, with its options "
            f"and image. Shorten {'it' if one else 'them'}")


def extra_sheets(team_size: int) -> int:
    """The question-only sheets a team gets besides its QR sheet: one sheet for every two
    students, rounded up, the QR sheet counted (1-2 students: none; 6: 2)."""
    return max(0, -(-team_size // 2) - 1)


class Builds:
    def __init__(self, rats, store: Store, folder: Path):
        self.rats, self.store, self.folder = rats, store, folder         # rats: rats.Rats
        self.data = folder.parent
        self.images = folder.parent / "images"                          # data/images/<rat id>/
        folder.mkdir(parents=True, exist_ok=True)
        store.fail_unfinished_builds()
        self._slots = threading.BoundedSemaphore(RUNNING)
        self._threads: dict[int, threading.Thread] = {}
        self._progress: dict[int, tuple[int, int]] = {}                 # running builds: (sheets done, of)

    def progress(self, build_id: int) -> dict | None:
        """How far a running build is: {"done", "total", "percent"} in sheets (team sheets
        count as sheets), or None when it isn't running in this process."""
        if build_id not in self._progress:
            return None
        done, total = self._progress[build_id]
        return {"done": done, "total": total, "percent": int(100 * done / total) if total else 0}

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
        if sum(b["state"] == "building" for r in self.store.rats(view.course_id)
               for b in self.store.builds(r["id"])) >= COURSE_BUILDS:
            raise RatFileError(f"{COURSE_BUILDS} builds of this course are under way: wait until one is done")
        if full := disk_full(self.folder):
            raise RatFileError(full[0].lower() + full[1:])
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

    def _sample(self, view, base_url: str) -> str:
        """LaTeX of one sample sheet, the questions and options in the order written, and
        with a tRAT a sample team sheet after it."""
        rat = view.rat
        sid = new_sheet_id()

        def written(ids: list[str]) -> list[KeyQuestion]:          # the order written, options too
            return [KeyQuestion(pos, qid, [o.id for o in rat.questions[qid].options])
                    for pos, qid in enumerate(ids, 1)]
        sheet = KeySheet(sid, qr_payload(sid), Student("preview", "Sample Student", "", "0"), 0,
                         written(rat.irat_questions))
        sheet.qr = qr_text(sid, self._sealer(view)(sheet))    # a QR of the real size
        team = view.row["has_trat"] and rat.trat_questions
        if not team:
            return render_document(rat, [sheet])
        where = base_url.rstrip("/").split("://", 1)[-1] + "/t"
        card = render_card(rat, TeamCard("1", 0, written(rat.trat_questions)),
                           "PREVIEW: not a team sheet", "", where)
        return ("\\documentclass[11pt]{article}\n\\usepackage{yarats-trat}\n\\begin{document}\n\n"
                + render_sheet(rat, sheet) + "\n\n" + card + "\n\n\\end{document}\n")

    def too_long(self, view) -> list[int]:
        """The questions that don't fit in one column of a page, by their number in the
        editor. A question is as tall in any order of its options, so one sample tells."""
        rat = view.rat
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            tex = Path(tmp) / "sheet.tex"
            tex.write_text(self._sample(view, "http://localhost"), encoding="utf-8")
            copy_images(rat, self.images / view.id, Path(tmp))
            compile_pdf(tex, background=True, timeout=TIMEOUT)
            log = tex.with_suffix(".log").read_text(errors="replace")
        return _too_long(log, rat, merged_order(rat.irat_questions, rat.trat_questions, list(rat.questions)))

    def preview(self, rat_id: str, base_url: str = "http://localhost:8000") -> dict:
        """Build the sample sheets now: {"ok": True, "pages", "length", "too_long" (the
        numbers of the questions that don't fit in a column), "too_long_text" (what to say
        about them), and with a tRAT "team_pages", "team_length"} or {"ok": False, "error",
        "question" (its number in the editor, if the error is in one), "log"}."""
        view = self.rats.get(rat_id)
        rat, team = view.rat, view.row["has_trat"] and view.rat.trat_questions
        source = self._sample(view, base_url)
        out = self.folder / "preview"
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            tex = Path(tmp) / "sheet.tex"
            tex.write_text(source, encoding="utf-8")
            copy_images(rat, self.images / rat_id, Path(tmp))
            order = merged_order(rat.irat_questions, rat.trat_questions, list(rat.questions))
            try:
                pdf = compile_pdf(tex)
            except RuntimeError as e:
                return {"ok": False, **_latex_error(str(e), source, rat.irat_questions,
                                                    rat.trat_questions if team else [], order)}
            log = tex.with_suffix(".log").read_text(errors="replace")
            numbers = _too_long(log, rat, order)
            long = {"too_long": numbers, "too_long_text": too_long_text(numbers) if numbers else ""}
            shutil.move(str(pdf), self.preview_pdf(rat_id))
        total = page_count(self.preview_pdf(rat_id))
        if not team:
            return {"ok": True, **long, "pages": total, "length": length_text(total)}
        pages = (_sheet_pages(log) or [1])[0]
        first = pages + 1 if pages % 2 == 0 else pages + 2              # the team sheet starts on a front
        team_pages = max(1, total - first + 1)
        return {"ok": True, **long, "pages": pages, "length": length_text(pages),
                "team_pages": team_pages,
                "team_length": f"{team_pages} page{'s' if team_pages != 1 else ''}"
                               + ("" if team_pages <= 2 else f": {(team_pages + 1) // 2} A4 sheets per team")}

    def preview_pdf(self, rat_id: str) -> Path:
        return self.folder / "preview" / f"{rat_id}.pdf"

    def length(self, build_id: int) -> str:
        """How long the students' sheets in a finished build are, from the pages LaTeX logs
        for each (yarats-irat.sty): the shuffled order can push only some of them over one
        A4 sheet. A build from before that line was logged only says which are over."""
        path, sheets = self.pdf(build_id), self.store.build_sheet_count(build_id)
        if path is None or not sheets:
            return ""
        log = path.with_suffix(".log")
        text = log.read_text(errors="replace") if log.is_file() else ""
        a4 = [(pages + 1) // 2 for pages in _sheet_pages(text)]
        over = sum(n > 1 for n in a4) if a4 else text.count("needs more than one")   # the log may wrap
        if not over:
            return "one A4 sheet per student"
        if over >= sheets:
            count = ("More than one A4 sheet" if not a4 else f"{a4[0]} A4 sheets" if len(set(a4)) == 1
                     else f"{min(a4)} to {max(a4)} A4 sheets")
            return f"{count} per student: print two-sided, keep each student's sheets together"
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

    def _sealer(self, view):
        """Seals a sheet's answer key for its QR (qrkey.py), with the course and the RAT's number."""
        course = self.store.course(view.course_id)
        number = view.row["number"] or split_title(view.rat.title)[0]
        return sealer(view.rat, course["code"], course["semester"], number)

    def _run(self, *args) -> None:
        with self._slots:                                       # wait for a turn
            self._build(*args)

    def _build(self, build_id: int, rat_id: str, students: list[Student], missing: bool,
               base_url: str) -> None:
        try:
            view = self.rats.get(rat_id)
            if numbers := self.too_long(view):
                raise RatFileError(too_long_text(numbers))
            seal = self._sealer(view)
            sheets = [plan_sheet(view.rat, s, seal=seal) for s in students]
            cards, rows = ([], []) if not view.row["has_trat"] else self._team_cards(view, sheets, missing,
                                                                                      base_url)
            out = self.folder / str(build_id)
            out.mkdir(parents=True, exist_ok=True)
            tex = out / "sheets.tex"
            where = base_url.split("://", 1)[-1] + "/t"
            size = 0
            with tex.open("w", encoding="utf-8") as f:
                for part in (cards_parts(view.rat, cards, where, sheets) if cards
                             else document_parts(view.rat, sheets)):
                    size += len(part)
                    if size > MAX_TEX:
                        raise RatFileError("the questions are too long to build a sheet for every student: "
                                           "shorten them")
                    f.write(part)
            copy_images(view.rat, self.images / rat_id, out)
            total = len(sheets) + len(cards)                  # each team's sheet is one part too

            def step(done: int) -> None:
                self._progress[build_id] = (done, total)
            step(0)
            pdf = compile_pdf(tex, background=True, progress=step,
                              timeout=TIMEOUT + SHEET_SECONDS * total)
            self.rats.import_key(AnswerKey(rat_id, load_layout().version, sheets), build_id, add=missing)
            if rows or not missing:
                self.store.save_team_sheets(rat_id, build_id, rows, add=missing)
            self.store.finish_build(build_id, "done", pdf=str(pdf.relative_to(self.folder)))
        except Exception as e:                       # LaTeX errors, a key that can't be stored, ...
            log.exception("build %s of %s failed", build_id, rat_id)
            self.store.finish_build(build_id, "failed", error=str(e)[-2000:])
        finally:
            self._progress.pop(build_id, None)


def _sheet_pages(log: str) -> list[int]:
    """The pages of each iRAT sheet in a LaTeX log (yarats-irat.sty)."""
    return [int(n) for n in re.findall(r"^YARATS-SHEET-PAGES=(\d+)", log, re.M)]


def _too_long(log: str, rat, order: list[str]) -> list[int]:
    """The questions taller than a column in the log of the sample sheets (questions in the
    order written), by their number in the editor (`order`)."""
    lists = {"irat": rat.irat_questions, "trat": rat.trat_questions}
    found = re.findall(r"^YARATS-TOO-LONG-(irat|trat)=(\d+)", log, re.M)
    return sorted({order.index(lists[where][int(n) - 1]) + 1 for where, n in found})


def _latex_error(message: str, source: str, irat: list[str], trat: list[str], order: list[str]) -> dict:
    """The first "! ..." line of a LaTeX failure, and which question it is in, by its
    number in the editor (`order`): from the "l.<line>" LaTeX gives, counting the
    \\begin{iratquestion} (the iRAT's questions in order) and then the
    \\begin{tratquestion} (the tRAT's) up to it."""
    lines = message.splitlines()
    error = next((ln[2:].strip() for ln in lines if ln.startswith("! ")), "LaTeX could not build the sheet")
    m = re.search(r"^l\.(\d+)", message, re.M)
    question = None
    if m:
        upto = [ln.lstrip() for ln in source.splitlines()[:int(m.group(1))]]
        on_team = sum(ln.startswith(r"\begin{tratquestion}") for ln in upto)
        on_irat = sum(ln.startswith(r"\begin{iratquestion}") for ln in upto)
        qid = (trat[on_team - 1] if on_team and on_team <= len(trat)
               else irat[on_irat - 1] if on_irat and on_irat <= len(irat) else None)
        question = order.index(qid) + 1 if qid in order else None
    return {"error": error, "question": question, "log": "\n".join(lines[-12:])}
