"""Read real phone photos of filled-in sheets (tests/images) and check every row
against tests/images/expected.json. A sheet whose photo isn't there yet is skipped.

Rows in the JSON (see "rules" there):
    {"letter": "B", "type": T}             one mark. T strong / normal / faint: read
                                           automatically as B. T very faint: B, or
                                           sent to the TA; never another letter
    {"letter": ["B", "D"], "type": T}      double answer: TA, reason "multiple"
                                           (with very faint marks: TA, any reason)
    {"letter": "C", "was": "A", "type": T} changed answer (A filled, X in C):
                                           TA, reason "multiple"
    {"letter": null, "type": "blank"}      nothing marked: TA, reason "empty"

A table of every row (expected, read, darkness) for all photos present:
    python -m tests.test_real_images
"""
import json
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)

from yarats.omr_prototype import find_sheet_id, read_sheet

IMAGES = Path(__file__).parent / "images"
SHEETS = json.loads((IMAGES / "expected.json").read_text(encoding="utf-8"))["sheets"]
STROKES = {"strong", "normal", "faint", "very faint"}


def read(case):
    gray = cv2.imread(str(IMAGES / case["file"]), cv2.IMREAD_GRAYSCALE)
    return gray, read_sheet(gray, case["options"], layout=case.get("layout"))


def to_ta(row, reason: str | None, what: str) -> str:
    """"" if the row went to the TA (for `reason`, if given), else what went wrong."""
    if row.result != "review":
        return f"{what} read automatically as {row.result}"
    if reason and row.reason != reason:
        return f"{what} sent to the TA as {row.reason!r}, expected {reason!r}"
    return ""


def problem(want: dict, row) -> str:
    """Why this row's reading breaks the rules, or ""."""
    letter, kind = want.get("letter"), want.get("type")
    if letter is None:                                   # blank on purpose
        return to_ta(row, "empty", "blank row")
    if kind not in STROKES:
        return f"unknown type {kind!r}"
    if isinstance(letter, list):                         # double answer
        return to_ta(row, None if kind == "very faint" else "multiple", f"double {'+'.join(letter)}")
    if "was" in want:                                    # changed answer: old filled, X in new
        return to_ta(row, "multiple", f"changed {want['was']}->{letter}")
    if row.result == letter:
        return ""
    if row.result == "review":
        return "" if kind == "very faint" else f"{kind} mark sent to the TA ({row.reason})"
    return f"read as {row.result}, expected {letter}"


@pytest.mark.parametrize("case", SHEETS, ids=[c["file"] for c in SHEETS])
def test_real_image(case):
    if not (IMAGES / case["file"]).is_file():
        pytest.skip(f"no photo yet: tests/images/{case['file']}")
    gray, got = read(case)
    assert find_sheet_id(gray) == case["sheet_id"]
    bad = []
    for row in got.rows:
        want = case["expected"].get(str(row.position))
        if want is None:
            bad.append(f"Q{row.position}: missing from expected.json")
        elif msg := problem(want, row):
            dark = " ".join(f"{v:+.2f}" for v in row.scores)
            bad.append(f"Q{row.position}: {msg}  [states {row.states}, darkness {dark}]")
    assert not bad, f"{case['file']} ({case['name']}):\n  " + "\n  ".join(bad)


def report() -> None:
    for case in SHEETS:
        if not (IMAGES / case["file"]).is_file():
            print(f"-- {case['file']}: no photo yet")
            continue
        _, got = read(case)
        print(f"== {case['file']}  {case['name']}  {case.get('pen') or ''}")
        for row in got.rows:
            want = case["expected"].get(str(row.position), {})
            res = row.result if row.result != "review" else f"TA:{row.reason}"
            ok = "  " if want and not problem(want, row) else "!!"
            exp = want.get("letter")
            exp = "blank" if exp is None else "+".join(exp) if isinstance(exp, list) \
                else f"{want['was']}->{exp}" if "was" in want else exp
            print(f"{ok} Q{row.position:<2} expect {exp:6} {want.get('type', '?'):10}"
                  f" read {res:16} {' '.join(f'{v:+.2f}' for v in row.scores)}")


if __name__ == "__main__":
    report()
