"""Build personalised iRAT sheets and their answer keys.

    python -m yarats.build_sheets examples/test_example.json examples/test_roster.json -o out

Writes
    out/<rat id>_irat.tex     LaTeX source, one \\begin{iratsheet} per student
    out/<rat id>_irat.pdf     printable sheets (if pdflatex is installed)
    out/<rat id>_key.json     per sheet: sheet id, student, seed, question order (pi)
                              and option order (sigma) -- everything needed to decode
                              a scan back to canonical questions and options
"""
from __future__ import annotations

import argparse
import json
import os
import random
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from . import LATEX_DIR
from .latex_text import to_latex
from .layout import load_layout
from .ratfile import Rat, Student, load_rat, load_roster
from .sheet_ids import display, new_sheet_id, qr_payload

LAYOUT_VERSION = load_layout().version   # recorded in the key; the reader uses it


def plan_sheet(rat: Rat, student: Student, sheet_id: str | None = None,
               seed: int | None = None) -> dict:
    """Draw pi and sigma for one student. Same seed -> same sheet."""
    sheet_id = sheet_id or new_sheet_id()
    seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(seed)
    order = rat.irat_questions[:]
    rng.shuffle(order)                                      # pi: position -> question
    questions = []
    for pos, qid in enumerate(order, start=1):
        opts = [o.id for o in rat.questions[qid].options]
        rng.shuffle(opts)                                   # sigma: letter -> option id
        questions.append({"position": pos, "question_id": qid, "options": opts})
    return {
        "sheet_id": sheet_id,
        "qr": qr_payload(sheet_id),
        "student": {"id": student.id, "name": student.name,
                    "student_no": student.student_no, "team": student.team},
        "seed": seed,
        "questions": questions,
    }


def render_sheet(rat: Rat, sheet: dict) -> str:
    st = sheet["student"]
    counts = ",".join(str(len(q["options"])) for q in sheet["questions"])
    rat_line = to_latex(rat.title)
    lines = [
        r"\begin{iratsheet}[",
        f"  rat={{{rat_line}}}, date={{{to_latex(rat.date or '')}}},",
        f"  name={{{to_latex(st['name'])}}}, studentno={{{to_latex(st['student_no'])}}},",
        f"  team={{{to_latex(st['team'] or '')}}},",
        f"  sheetid={{{display(sheet['sheet_id'])}}}, qrdata={{{sheet['qr']}}},",
        f"  optioncounts={{{counts}}}]",
    ]
    for q in sheet["questions"]:
        question = rat.questions[q["question_id"]]
        by_id = {o.id: o for o in question.options}
        lines.append(f"  \\begin{{iratquestion}}{{{to_latex(question.stem)}}}")
        for oid in q["options"]:
            lines.append(f"    \\opt{{{to_latex(by_id[oid].text)}}}")
        lines.append(r"  \end{iratquestion}")
    lines.append(r"\end{iratsheet}")
    return "\n".join(lines)


def render_document(rat: Rat, sheets: list[dict]) -> str:
    body = "\n\n".join(render_sheet(rat, s) for s in sheets)
    return ("\\documentclass[11pt]{article}\n\\usepackage{yarats-irat}\n"
            "\\begin{document}\n\n" + body + "\n\n\\end{document}\n")


def compile_pdf(tex_path: Path) -> Path:
    exe = shutil.which("pdflatex")
    if not exe:
        raise RuntimeError("pdflatex not found; the .tex file was written but not compiled")
    env = dict(os.environ, TEXINPUTS=f"{LATEX_DIR}{os.pathsep}" + os.environ.get("TEXINPUTS", ""))
    run = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", tex_path.name],
                         cwd=tex_path.parent, env=env, capture_output=True, text=True)
    log = tex_path.with_suffix(".log")
    if run.returncode != 0:
        tail = "\n".join(run.stdout.splitlines()[-25:])
        raise RuntimeError(f"pdflatex failed (see {log}):\n{tail}")
    warnings = [l for l in log.read_text(errors="replace").splitlines() if "yarats-irat Warning" in l]
    for w in warnings:
        print("LaTeX:", w, file=sys.stderr)
    return tex_path.with_suffix(".pdf")


def build(rat_path: str | Path, roster_path: str | Path, out_dir: str | Path,
          strict: bool = False, compile: bool = True) -> dict:
    rat = load_rat(rat_path, strict=strict)
    for w in rat.warnings:
        print("warning:", w, file=sys.stderr)
    students = sorted(load_roster(roster_path), key=lambda s: (s.team_sort_key, s.name))
    sheets = [plan_sheet(rat, s) for s in students]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tex = out / f"{rat.id}_irat.tex"
    tex.write_text(render_document(rat, sheets), encoding="utf-8")
    key = {"rat_id": rat.id, "layout": LAYOUT_VERSION, "sheets": sheets}
    key_path = out / f"{rat.id}_key.json"
    key_path.write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")
    result = {"tex": tex, "key": key_path, "pdf": None}
    if compile:
        result["pdf"] = compile_pdf(tex)
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build personalised iRAT sheets")
    p.add_argument("rat", help="RAT file (yarats/rat-v1 JSON)")
    p.add_argument("roster", help="roster JSON")
    p.add_argument("-o", "--out", default="out", help="output folder (default: out)")
    p.add_argument("--strict", action="store_true", help="refuse questions that are not filled in")
    p.add_argument("--no-pdf", action="store_true", help="write .tex and key only")
    a = p.parse_args(argv)
    r = build(a.rat, a.roster, a.out, strict=a.strict, compile=not a.no_pdf)
    for k in ("pdf", "tex", "key"):
        if r[k]:
            print(f"{k}: {r[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
