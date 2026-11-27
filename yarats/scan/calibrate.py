"""Check and tune the reader on real filled-in sheets.

A folder holds the sheets and expected.json, which says per sheet what was marked
on each row. The sheets are either photos (each case names its "file"), or one
scanned PDF: expected.json then names the "pdf" and the answer "key", and each case
its "sheet_id" (tests/scans, made by tests/scans/make_testbed.py). Rows:
    {"letter": "B", "type": T}             one mark. T strong / normal / faint: must be
                                           read automatically as B. T very faint, tick,
                                           x only or sloppy: B, or sent to the TA;
                                           never another letter
    {"letter": ["B", "D"], "type": T}      double answer: TA, reason "multiple"
                                           (with very faint marks: TA, any reason)
    {"letter": "C", "was": "A", "type": T} changed answer (A filled, X in C):
                                           TA, reason "multiple"
    {"letter": "C", "erased": "A", "type": "erased"}
                                           A filled and erased, then C filled: C, or
                                           sent to the TA; never another letter
    {"letter": null, "type": "blank"}      nothing marked: TA, reason "empty"
A case with "blank_sheet": true must read as a blank sheet; one with "missing": true
must not be in the scan (a sheet not handed in).

    python -m yarats.scan.calibrate [folder]

prints every row (expected, read, each bubble's darkness; !! = breaks the rules) and
per type the darkness range of the intended marks and of the empty bubbles, which is
what choosing thresholds needs (rules.Thresholds).
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2

from ..layout import LETTERS
from .read import read_sheet
from .result import RowRead, SheetRead
from .rules import DEFAULT, Thresholds

STROKES = ("strong", "normal", "faint", "very faint", "tick", "x only", "sloppy", "erased")
LENIENT = ("very faint", "tick", "x only", "sloppy", "erased")     # the letter or the TA, never another
DEFAULT_FOLDER = Path(__file__).resolve().parents[2] / "tests" / "images"


def load_cases(folder: Path = DEFAULT_FOLDER) -> list[dict]:
    """The sheets of expected.json, each with "path" set to its photo, or to the
    folder's scanned PDF (then also "key")."""
    data = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    if "pdf" in data:
        return [{**c, "path": folder / data["pdf"], "key": folder / data["key"]} for c in data["sheets"]]
    return [{**c, "path": folder / c["file"]} for c in data["sheets"]]


def read_case(case: dict, thresholds: Thresholds = DEFAULT) -> tuple[object, SheetRead]:
    gray = cv2.imread(str(case["path"]), cv2.IMREAD_GRAYSCALE)
    return gray, read_sheet(gray, case["options"], layout=case.get("layout"), thresholds=thresholds)


def read_scans(pdf: Path, key: Path, thresholds: Thresholds = DEFAULT) -> list:
    """Every page of a scanned PDF (pdf.PageRead), read with the answer key."""
    from ..key import AnswerKey
    from .pdf import key_lookup, read_pdf
    return list(read_pdf(pdf, key_lookup(AnswerKey.load(key)), thresholds=thresholds))


def read_cases(folder: Path = DEFAULT_FOLDER, thresholds: Thresholds = DEFAULT):
    """(case, SheetRead or None) for every case whose sheet is there: from its photo,
    or found by sheet id in the scanned PDF (None: not found in it)."""
    cases = [c for c in load_cases(folder) if c["path"].is_file()]
    if cases and "sheet_id" in cases[0]:
        found = {p.sheet_id: p.read for p in read_scans(cases[0]["path"], cases[0]["key"], thresholds)
                 if p.read is not None}
        return [(c, found.get(c["sheet_id"])) for c in cases]
    return [(c, read_case(c, thresholds)[1]) for c in cases]


def _to_ta(row: RowRead, reason: str | None, what: str) -> str:
    """"" if the row went to the TA (for `reason`, if given), else what went wrong."""
    if row.result != "review":
        return f"{what} read automatically as {row.result}"
    if reason and row.reason != reason:
        return f"{what} sent to the TA as {row.reason!r}, expected {reason!r}"
    return ""


def problem(want: dict, row: RowRead) -> str:
    """Why this row's reading breaks the rules above, or ""."""
    letter, kind = want.get("letter"), want.get("type")
    if letter is None:                                   # blank on purpose
        return _to_ta(row, "empty", "blank row")
    if kind not in STROKES:
        return f"unknown type {kind!r}"
    if "erased" in want and row.result == want["erased"]:
        return f"erased {want['erased']} read as the answer"
    if isinstance(letter, list):                         # double answer
        return _to_ta(row, None if kind == "very faint" else "multiple", f"double {'+'.join(letter)}")
    if "was" in want:                                    # changed answer: old filled, X in new
        return _to_ta(row, "multiple", f"changed {want['was']}->{letter}")
    if row.result == letter:
        return ""
    if row.result == "review":
        return "" if kind in LENIENT else f"{kind} mark sent to the TA ({row.reason})"
    return f"read as {row.result}, expected {letter}"


def problems(case: dict, read: SheetRead) -> list[str]:
    if case.get("blank_sheet"):
        return [] if read.blank else ["a blank sheet not read as blank"]
    out = []
    for row in read.rows:
        want = case["expected"].get(str(row.position))
        if want is None:
            out.append(f"Q{row.position}: missing from expected.json")
        elif msg := problem(want, row):
            dark = " ".join(f"{v:+.2f}" for v in row.scores)
            out.append(f"Q{row.position}: {msg}  [states {row.states}, darkness {dark}]")
    return out


def _label(want: dict) -> str:
    letter = want.get("letter")
    if letter is None:
        return "blank"
    if isinstance(letter, list):
        return "+".join(letter)
    if "erased" in want:
        return f"{want['erased']}~>{letter}"
    return f"{want['was']}->{letter}" if "was" in want else letter


def _marked(want: dict) -> dict[int, str]:
    """Bubble index -> what kind of mark the row's expectation puts there."""
    letter = want.get("letter")
    if letter is None:
        return {}
    if isinstance(letter, list):
        return {LETTERS.index(x): want["type"] for x in letter}
    if "erased" in want:
        return {LETTERS.index(want["erased"]): "erased away", LETTERS.index(letter): "normal"}
    if "was" in want:
        return {LETTERS.index(want["was"]): want["type"], LETTERS.index(letter): "X"}
    return {LETTERS.index(letter): want["type"]}


def report(folder: Path = DEFAULT_FOLDER, thresholds: Thresholds = DEFAULT, out=sys.stdout) -> int:
    """Print every row and the darkness ranges; returns the number of rows that break the rules."""
    ranges: dict[str, list[float]] = defaultdict(list)
    bad = 0
    for case, read in read_cases(folder, thresholds):
        name = case.get("file") or case["sheet_id"]
        if case.get("missing"):
            print(f"{'!!' if read else '  '} {name}  {case['name']}: not handed in, "
                  + ("but found in the scan" if read else "and not in the scan"), file=out)
            bad += read is not None
            continue
        if read is None:
            print(f"!! {name}  {case['name']}: not found in the scan", file=out)
            bad += 1
            continue
        print(f"== {name}  {case['name']}  {case.get('pen') or ''}"
              + ("  (blank sheet: " + ("read as blank)" if read.blank else "NOT read as blank)")
                 if case.get("blank_sheet") else ""), file=out)
        bad += bool(case.get("blank_sheet") and not read.blank)
        for row in read.rows:
            want = case["expected"].get(str(row.position), {})
            msg = problem(want, row) if want else "missing from expected.json"
            bad += bool(msg)
            res = row.result if row.result != "review" else f"TA:{row.reason}"
            print(f"{'!!' if msg else '  '} Q{row.position:<2} expect {_label(want):6} "
                  f"{want.get('type', '?'):10} read {res:16} "
                  + " ".join(f"{v:+.2f}" for v in row.scores), file=out)
            marked = _marked(want)
            for k, v in enumerate(row.scores):
                ranges[marked.get(k, "empty")].append(v)
    if ranges:
        print(f"\nDarkness by kind of mark (filled > {thresholds.filled}, "
              f"uncertain > {thresholds.uncertain}, margin {thresholds.margin}):", file=out)
        for kind in (*STROKES, "erased away", "X", "empty"):
            if ranges.get(kind):
                v = ranges[kind]
                print(f"  {kind:10} n={len(v):<3} min {min(v):+.3f}  max {max(v):+.3f}", file=out)
    print(f"\n{bad} row(s) break the rules", file=out)
    return bad


if __name__ == "__main__":
    sys.exit(1 if report(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER) else 0)
