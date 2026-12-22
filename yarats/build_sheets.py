"""Build personalised iRAT sheets and their answer keys.

    python -m yarats.build_sheets examples/test_example.json examples/test_roster.json -o out

Writes
    out/<rat id>_irat.tex     LaTeX source, one \\begin{iratsheet} per student
    out/<rat id>_irat.pdf     printable sheets (if pdflatex is installed)
    out/<rat id>_key.json     per sheet: sheet id, student, seed, question order (pi)
                              and option order (sigma) -- everything needed to decode
                              a scan back to canonical questions and options

With --answers-in-qr each sheet's QR holds its answer key too ("Y2", qrkey.py; needs
the scan extra: OpenCV makes the code, cryptography seals it), as the site's sheets do.
"""
from __future__ import annotations

import argparse
import os
import random
import secrets
import shutil
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path

from . import LATEX_DIR
from .key import AnswerKey, KeyQuestion, KeySheet
from .latex_text import plain, to_latex
from .layout import load_layout
from .ratfile import Rat, Student, load_rat, load_roster
from .sheet_ids import display, new_sheet_id, qr_payload


def copy_images(rat: Rat, source: Path, target: Path) -> None:
    """Put the RAT's images next to the .tex that \\includegraphics reads them from."""
    for q in rat.questions.values():
        if q.image and (source / q.image).is_file():
            dest = target / q.image
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / q.image, dest)


def plan_sheet(rat: Rat, student: Student, sheet_id: str | None = None,
               seed: int | None = None, seal: Callable[[KeySheet], str] | None = None) -> KeySheet:
    """Draw pi and sigma for one student. Same seed -> same sheet. With `seal` (a
    sheet -> its encrypted record, see qrkey.py), the QR holds the sheet's answer key
    too ("Y2"); without, only its id ("Y1")."""
    sheet_id = sheet_id or new_sheet_id()
    seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(seed)
    order = rat.irat_questions[:]
    rng.shuffle(order)                                      # pi: position -> question
    questions = []
    for pos, qid in enumerate(order, start=1):
        opts = [o.id for o in rat.questions[qid].options]
        rng.shuffle(opts)                                   # sigma: letter -> option id
        questions.append(KeyQuestion(pos, qid, opts))
    sheet = KeySheet(sheet_id, qr_payload(sheet_id), student, seed, questions)
    if seal is not None:
        from .qrkey import qr_text
        sheet.qr = qr_text(sheet.sheet_id, seal(sheet))
    return sheet


def sealer(rat: Rat, course_code: str, semester: str, number: int | None,
           layout: str | None = None) -> Callable[[KeySheet], str]:
    """`seal` for plan_sheet: each sheet's record, sealed for its QR (qrkey.py)."""
    from .qrkey import record_for, seal
    layout = layout or load_layout().version
    return lambda sheet: seal(record_for(rat, sheet, layout, course_code, semester, number), sheet.sheet_id)


def render_sheet(rat: Rat, sheet: KeySheet) -> str:
    st = sheet.student
    counts = ",".join(map(str, sheet.option_counts))
    lines = [
        r"\begin{iratsheet}[",
        f"  rat={{{to_latex(rat.title)}}}, date={{{to_latex(rat.date or '')}}},",
        f"  name={{{to_latex(st.name)}}},",              # only name and team are printed
        f"  team={{{to_latex(st.team or '')}}},",
        f"  sheetid={{{display(sheet.sheet_id)}}}, qrdata={{{sheet.qr}}},{qr_drawn(sheet.qr)}",
        f"  optioncounts={{{counts}}}]",
    ]
    for q in sheet.questions:
        question = rat.questions[q.question_id]
        by_id = {o.id: o for o in question.options}
        image = f"[\\iratimage{{{plain(question.image)}}}]" if question.image else ""
        lines.append(f"  \\begin{{iratquestion}}{image}{{{to_latex(question.stem)}}}")
        for oid in q.options:
            lines.append(f"    \\opt{{{to_latex(by_id[oid].text)}}}")
        lines.append(r"  \end{iratquestion}")
    lines.append(r"\end{iratsheet}")
    return "\n".join(lines)


def qr_drawn(qr: str) -> str:
    """For a "Y2" QR: the code made here and drawn by LaTeX as squares (qrkey.py says why)."""
    if not qr.startswith("Y2:"):
        return ""
    from .qrkey import qr_modules, tikz_path
    modules = qr_modules(qr)
    return f"\n  qrmodules={len(modules)}, qrpath={{{tikz_path(modules)}}},"


# After each sheet (or team sheet) of a document: pdflatex says so on its terminal, which
# compile_pdf reads as it runs to report progress (the site's builds of 300 sheets take minutes).
SHEET_DONE = "YARATS-SHEET-DONE"
SHEET_DONE_TEX = f"\\typeout{{{SHEET_DONE}}}"


def document_parts(rat: Rat, sheets: list[KeySheet]) -> Iterator[str]:
    """The LaTeX document piece by piece, a sheet at a time (300 sheets needn't be in memory at once)."""
    yield "\\documentclass[11pt]{article}\n\\usepackage{yarats-irat}\n\\begin{document}\n\n"
    for s in sheets:
        yield render_sheet(rat, s) + "\n" + SHEET_DONE_TEX + "\n\n"
    yield "\\end{document}\n"


def render_document(rat: Rat, sheets: list[KeySheet]) -> str:
    return "".join(document_parts(rat, sheets))


TIMEOUT = 120                 # seconds pdflatex may take, unless the caller knows better


def compile_pdf(tex_path: Path, background: bool = False,
                progress: Callable[[int], None] | None = None, timeout: float = TIMEOUT) -> Path:
    """pdflatex on `tex_path`. With `background` (the site's builds), at a low CPU
    priority (`nice`), so that the site answers first when the CPU is busy. With
    `progress`, it is called with the number of sheets done so far (SHEET_DONE) while
    pdflatex runs; TeX shows them at the latest when it writes the next page. After
    `timeout` seconds it is stopped (RuntimeError)."""
    exe = shutil.which("pdflatex")
    if not exe:
        raise RuntimeError("pdflatex not found. The .tex file was written but not compiled")
    env = dict(os.environ, TEXINPUTS=f"{LATEX_DIR}{os.pathsep}" + os.environ.get("TEXINPUTS", ""))
    nice = shutil.which("nice") if background else None
    cmd = [*([nice, "-n", "10"] if nice else []),
           exe, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", tex_path.name]
    lines, done, late = deque(maxlen=200), 0, threading.Event()       # only the end is shown
    with subprocess.Popen(cmd, cwd=tex_path.parent, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace") as proc:
        def stop() -> None:
            late.set()
            proc.kill()
        timer = threading.Timer(timeout, stop)
        timer.start()
        try:
            for line in proc.stdout:
                lines.append(line)
                if progress is not None and SHEET_DONE in line:
                    done += 1
                    progress(done)
            proc.wait()
        finally:
            timer.cancel()
    returncode, stdout = proc.returncode, "".join(lines)
    if late.is_set():
        raise RuntimeError(f"pdflatex was stopped after {timeout:.0f} seconds: building takes too long")
    log = tex_path.with_suffix(".log")
    if returncode != 0:
        tail = "\n".join(stdout.splitlines()[-25:])
        raise RuntimeError(f"pdflatex failed (see {log}):\n{tail}")
    warnings = [l for l in log.read_text(errors="replace").splitlines() if "yarats-irat Warning" in l]
    for w in warnings:
        print("LaTeX:", w, file=sys.stderr)
    return tex_path.with_suffix(".pdf")


def build(rat_path: str | Path, roster_path: str | Path, out_dir: str | Path,
          strict: bool = False, compile: bool = True, answers_in_qr: bool = False) -> dict:
    """With `answers_in_qr`, the QRs hold each sheet's answer key (qrkey.py)."""
    rat = load_rat(rat_path, strict=strict)
    for w in rat.warnings:
        print("warning:", w, file=sys.stderr)
    students = sorted(load_roster(roster_path), key=lambda s: (s.team_sort_key, s.name))
    seal = None
    if answers_in_qr:
        from .ratmd import split_title
        course = rat.course
        seal = sealer(rat, course.get("code", ""), course.get("semester", ""), split_title(rat.title)[0])
    sheets = [plan_sheet(rat, s, seal=seal) for s in students]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tex = out / f"{rat.id}_irat.tex"
    tex.write_text(render_document(rat, sheets), encoding="utf-8")
    key_path = out / f"{rat.id}_key.json"
    AnswerKey(rat.id, load_layout().version, sheets).save(key_path)   # the reader uses the layout
    result = {"tex": tex, "key": key_path, "pdf": None}
    if compile:
        copy_images(rat, Path(rat_path).parent, out)          # images sit next to the RAT file
        result["pdf"] = compile_pdf(tex)
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build personalised iRAT sheets")
    p.add_argument("rat", help="RAT file (yarats/rat-v1 JSON)")
    p.add_argument("roster", help="roster JSON")
    p.add_argument("-o", "--out", default="out", help="output folder (default: out)")
    p.add_argument("--strict", action="store_true", help="refuse questions that are not filled in")
    p.add_argument("--no-pdf", action="store_true", help="write .tex and key only")
    p.add_argument("--answers-in-qr", action="store_true",
                   help="put each sheet's answer key in its QR, as the site does (recovery/README.md)")
    a = p.parse_args(argv)
    r = build(a.rat, a.roster, a.out, strict=a.strict, compile=not a.no_pdf, answers_in_qr=a.answers_in_qr)
    for k in ("pdf", "tex", "key"):
        if r[k]:
            print(f"{k}: {r[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
