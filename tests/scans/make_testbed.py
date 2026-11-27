# ruff: noqa: E501  (question and plan data, kept one item a line)
"""The printer-scan testbed: a RAT, 15 fictional students, their sheets, and what to
mark on each. The sheets are built once: running it again keeps them (and their
key) and rewrites only expected.json and INSTRUCTIONS.md. --new-sheets builds new ones,
which means printing again.

    python -m tests.scans.make_testbed [--new-sheets]

Writes in tests/scans/: testbed_rat.json, testbed_roster.json, testbed_sheets.pdf
(to print), testbed_key.json, expected.json (what the reader must make of every
row, rules in yarats/scan/calibrate.py) and INSTRUCTIONS.md (what to do).
The scanned stack goes in as testbed_scan.pdf; tests/test_printer_scans.py reads it.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from yarats.build_sheets import build
from yarats.key import AnswerKey

HERE = Path(__file__).resolve().parent
LETTERS = "ABCDE"


def q(qid, stem, options, correct):
    return {"id": qid, "stem": stem, "note": "", "correct": correct,
            "options": [{"id": "abcde"[i], "text": t} for i, t in enumerate(options)]}


# 20 questions (the whole grid): 5 with five options, 9 with four, 4 with three, 2 with two,
# so every bubble column gets marks. Short, so a sheet stays one A4 sheet.
QUESTIONS = [
    q("q01", "Which layer of the TCP/IP model does IP belong to?",
      ["Application", "Transport", "Network", "Link", "Physical"], "c"),
    q("q02", "How many bits are in an IPv4 address?", ["8", "16", "32", "64", "128"], "c"),
    q("q03", "Which port does HTTPS use by default?", ["21", "25", "53", "80", "443"], "e"),
    q("q04", "What is $2^{10}$?", ["$512$", "$1000$", "$1024$", "$2048$", "$4096$"], "c"),
    q("q05", "Which of these is a transport protocol?", ["HTTP", "TCP", "DNS", "ARP", "Ethernet"], "b"),
    q("q06", "What does DNS translate?",
      ["Names to IP addresses", "IP addresses to MAC addresses", "Ports to services", "MAC addresses to names"], "a"),
    q("q07", "Which protocol gives reliable, in-order delivery?", ["UDP", "TCP", "IP", "ICMP"], "b"),
    q("q08", "Where does a UML state machine start?",
      ["In the initial pseudostate", "In the final state", "In a choice", "In any state"], "a"),
    q("q09", "What does a router forward packets on?",
      ["The destination IP address", "The MAC address", "The port number", "The payload"], "a"),
    q("q10", "$L = 8000$ bits sent in $1$ ms is a rate of",
      ["$8$ Mbit/s", "$8$ kbit/s", "$80$ Mbit/s", "$0.8$ Mbit/s"], "a"),
    q("q11", "Which tool sends ICMP echo requests?", ["ping", "ssh", "ftp", "curl"], "a"),
    q("q12", "What does ARP find?",
      ["The MAC address for an IP address", "The IP address for a name", "The port of a service", "A route"], "a"),
    q("q13", "Which address is private?", ["192.168.1.10", "8.8.8.8", "130.237.1.1", "1.1.1.1"], "a"),
    q("q14", "What does a switch forward frames on?",
      ["MAC addresses", "IP addresses", "Port numbers", "DNS names"], "a"),
    q("q15", "UDP is", ["connectionless", "connection-oriented", "a link layer protocol"], "a"),
    q("q16", "How many messages does the TCP handshake have?", ["2", "3", "4"], "b"),
    q("q17", "Which is quicker to start sending?", ["UDP", "TCP", "Neither"], "a"),
    q("q18", "$\\log_2 8$ is", ["$3$", "$4$", "$8$"], "a"),
    q("q19", "TCP has flow control.", ["True", "False"], "a"),
    q("q20", "An IPv6 address has 128 bits.", ["True", "False"], "a"),
]

RAT = {
    "format": "yarats/rat-v1",
    "course": {"code": "TESTBED", "semester": "2026H", "name": "Printer scan testbed"},
    "rat": {"id": "testbed-rat01", "number": 1, "topic": "Testbed", "title": "RAT 1 · Testbed", "date": None,
            "irat": {"questions": [x["id"] for x in QUESTIONS]},
            "trat": {"questions": None, "scoring": "first_attempt"}},
    "questions": QUESTIONS,
}

ROSTER = {"students": [{"id": f"tb{i:02d}", "name": f"Testbed {i:02d}", "student_no": f"tb{i:02d}",
                        "team": str((i - 1) // 3 + 1)} for i in range(1, 16)]}

# What to do on each sheet: the pen, the mark on most rows, the rows that differ, and
# "marks": rows filled in differently from the plan (row -> its expectation as done).
# Kinds (rules in yarats/scan/calibrate.py): strong, normal, faint, very faint, tick,
# x only, sloppy (one bubble each), double, changed, erased, blank.
BLACK, BLUE, ROLLER, PENCIL = ("black Pilot Hi-Tecpoint V7", "blue ballpoint pen", "blue Q-Connect ink roller",
                              "pencil")
SHEETS = {
    1: {"pen": BLACK, "kind": "normal", "about": "the baseline: a normal fill on every row"},
    2: {"pen": ROLLER, "kind": "normal", "about": "the baseline in blue roller ink"},
    3: {"pen": BLACK, "kind": "strong", "about": "every bubble blacked in completely",
        "marks": {5: {"letter": "B", "type": "strong"}, 6: {"letter": "A", "type": "strong"},
                  7: {"letter": "D", "type": "strong"}}},
    4: {"pen": BLUE, "kind": "faint", "about": "light marks: two or three thin strokes"},
    5: {"pen": PENCIL, "kind": "normal", "about": "pencil, a normal fill"},
    6: {"pen": PENCIL, "kind": "faint", "about": "light pencil, and three changed answers",
        "rows": {4: "changed", 10: "changed", 16: "changed"}},
    7: {"pen": ROLLER, "kind": "normal", "about": "wet ink from a roller pen"},
    8: {"pen": ROLLER, "kind": "strong", "about": "roller ink blacked in, which may show through the paper"},
    9: {"pen": BLACK, "kind": "normal", "about": "changed answers (one bubble filled, X in another)",
        "rows": {r: "changed" for r in (2, 4, 6, 8, 10, 12, 14, 16)},
        "marks": {13: {"letter": "B", "type": "normal"}}},
    10: {"pen": BLUE, "kind": "normal", "about": "two answers on a row, and rows left empty",
         "rows": {**{r: "double" for r in (1, 5, 9, 13, 17)}, **{r: "blank" for r in (3, 7, 11, 15, 19)}},
         "marks": {6: {"letter": "A", "type": "normal"}, 8: {"letter": "A", "type": "normal"}}},
    # 11 to 15 were planned with marks (dots and ticks, a usual student upside down and
    # folded, sloppy fills); 11 to 14 are handed in empty instead, 15 not at all.
    11: {"pen": "none", "kind": "blank", "about": "handed in empty", "blank": True},
    12: {"pen": "none", "kind": "blank", "about": "handed in empty", "blank": True},
    13: {"pen": "none", "kind": "blank", "about": "handed in empty, scanned upside down", "blank": True,
         "handling": "Put this sheet into the stack upside down (turned 180 degrees)."},
    14: {"pen": "none", "kind": "blank", "about": "handed in empty, folded", "blank": True,
         "handling": "Fold this sheet in four, then unfold it, before it goes into the stack."},
    15: {"pen": "none", "kind": "blank", "about": "not handed in", "missing": True},
}

HOW = {
    "strong": "Black the bubble in completely, pressing hard.",
    "normal": "Fill the bubble the way you usually would (a quick fill covering most of it).",
    "faint": "Two or three light, thin strokes in the bubble, little pressure.",
    "very faint": "A small dot, or one very light stroke, in the bubble.",
    "tick": "A tick mark through the bubble, nothing else.",
    "x only": "Just an X in the bubble, nothing else on the row.",
    "sloppy": "A quick fill that goes over the bubble's edge into the gap beside it (not into the next bubble).",
    "double": "Fill both bubbles normally.",
    "changed": "Fill the first bubble normally, then draw an X in the second and write its letter "
               "to the right of the row (as the legend on the sheet shows).",
    "erased": "Fill the first bubble, erase it as well as you can, then fill the second normally.",
    "blank": "Leave the row empty.",
}


# Sheets 04 to 10 follow a pattern, easier to fill in without mistakes (01 to 03 were
# done before, with letters spread out). A letter the row doesn't have becomes its
# rightmost bubble; the second bubble of a double or changed answer is the next one
# to the right, from A again at the end of the row.
BLOCKS = "A on rows 1 to 5, B on 6 to 10, C on 11 to 15, D on 16 to 20"
CYCLE = "A, B, C, D, A, B, C, D, … down the rows"
PATTERNS = {n: BLOCKS if n % 2 == 0 else CYCLE for n in range(4, 11)}


def pattern_index(n: int, row: int) -> int | None:
    if n not in PATTERNS:
        return None
    return (row - 1) // 5 if PATTERNS[n] is BLOCKS else (row - 1) % 4


def plan_row(n: int, row: int, options: int, kind: str) -> dict:
    """The expectation for one row: sheet n, printed row `row` with `options` bubbles."""
    k = pattern_index(n, row)
    k = (row + n) % options if k is None else min(k, options - 1)
    first, other = LETTERS[k], LETTERS[(k + 1) % options]
    if kind == "blank":
        return {"letter": None, "type": "blank"}
    if kind == "double":
        return {"letter": [first, other], "type": "normal"}
    if kind == "changed":
        return {"letter": other, "was": first, "type": "normal"}
    if kind == "erased":
        return {"letter": other, "erased": first, "type": "erased"}
    return {"letter": first, "type": kind}


def label(want: dict) -> str:
    """The kind of mark a row asks for (a key of HOW)."""
    if want["letter"] is None:
        return "blank"
    if isinstance(want["letter"], list):
        return "double"
    return "changed" if "was" in want else "erased" if "erased" in want else want["type"]


def say(want: dict) -> str:
    """The instruction for one row, as the person filling it in reads it."""
    kind, letter = want["type"], want["letter"]
    if letter is None:
        return "leave empty"
    if isinstance(letter, list):
        return f"**{letter[0]} and {letter[1]}**, both filled"
    if "was" in want:
        return f"fill **{want['was']}**, then X in **{letter}** and write {letter} beside the row"
    if "erased" in want:
        return f"fill **{want['erased']}**, erase it, then fill **{letter}**"
    return f"**{letter}**, {kind}"


def main(new_sheets: bool = False) -> None:
    """Writes expected.json and INSTRUCTIONS.md for the sheets in testbed_key.json; builds
    the sheets (and a new key) only if there are none yet, or with `new_sheets`."""
    if new_sheets or not (HERE / "testbed_key.json").is_file():
        (HERE / "testbed_rat.json").write_text(json.dumps(RAT, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        (HERE / "testbed_roster.json").write_text(json.dumps(ROSTER, indent=1) + "\n", encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            res = build(HERE / "testbed_rat.json", HERE / "testbed_roster.json", Path(tmp))
            shutil.copyfile(res["pdf"], HERE / "testbed_sheets.pdf")
            shutil.copyfile(res["key"], HERE / "testbed_key.json")
    key = AnswerKey.load(HERE / "testbed_key.json")
    by_name = {s.student.name: s for s in key.sheets}

    sheets, text = [], [INTRO]
    for n, plan in SHEETS.items():
        ks = by_name[f"Testbed {n:02d}"]
        counts = ks.option_counts
        if plan.get("missing"):
            sheets.append({"name": ks.student.name, "sheet_id": ks.sheet_id, "about": plan["about"], "missing": True})
            text += [f"\n## Testbed {n:02d}: {plan['about']}\n", "**Leave this sheet out of the stack.**"]
            continue
        rows = {pos: plan_row(n, pos, counts[pos - 1], plan.get("rows", {}).get(pos, plan["kind"]))
                for pos in range(1, len(counts) + 1)}
        rows.update(plan.get("marks", {}))
        sheets.append({"name": ks.student.name, "sheet_id": ks.sheet_id, "pen": plan["pen"], "about": plan["about"],
                       **({"blank_sheet": True} if plan.get("blank") else {}),
                       **({"handling": plan["handling"]} if plan.get("handling") else {}),
                       "options": counts, "expected": {str(p): w for p, w in rows.items()}})
        text += [f"\n## Testbed {n:02d}: {plan['about']}\n", f"Pen: **{plan['pen']}**."]
        if n in PATTERNS:
            text.append(f"Pattern: **{PATTERNS[n]}**. A row too short for its letter: its rightmost "
                        "bubble (marked *last* below).")
        if plan.get("handling"):
            text.append(f"**{plan['handling']}**")
        if plan.get("blank"):
            text.append("Don't write anything on it. It still goes in the stack.")
            continue
        kinds = [k for k in HOW if k in {label(w) for w in rows.values()}]
        text.append("\n" + " ".join(f"*{k}*: {HOW[k]}" for k in kinds) + "\n")
        text.append("| Row | Mark | Row | Mark |\n| ---: | --- | ---: | --- |")
        def cell(pos, n=n, rows=rows, counts=counts, marks=plan.get("marks", {})):
            k = pattern_index(n, pos)
            short = (k is not None and k >= counts[pos - 1] and pos not in marks
                     and rows[pos]["letter"] is not None)
            return say(rows[pos]) + (" *last*" if short else "")

        for pos in range(1, 11):
            text.append(f"| {pos} | {cell(pos)} | {pos + 10} | {cell(pos + 10)} |")
    expected = {
        "about": "Printer scans of the testbed sheets (tests/scans/make_testbed.py): what the reader must make "
                 "of every row. Rows are the printed question numbers, letters the printed letters "
                 "(A = leftmost bubble). Rules: yarats/scan/calibrate.py.",
        "pdf": "testbed_scan.pdf", "key": "testbed_key.json", "sheets": sheets}
    (HERE / "expected.json").write_text(json.dumps(expected, indent=1) + "\n", encoding="utf-8")
    used = {label(w) for c in sheets for w in c.get("expected", {}).values()}
    intro = INTRO.format(pens=", ".join(sorted({p["pen"] for p in SHEETS.values()} - {"none"})),
                         kinds="\n".join(f"- *{k}*: {v}" for k, v in HOW.items() if k in used))
    (HERE / "INSTRUCTIONS.md").write_text("\n".join([intro, *text[1:]]) + OUTRO, encoding="utf-8")
    print(f"wrote {len(sheets)} sheets to {HERE}")


INTRO = """# The printer-scan testbed: what to do

This testbed checks the reader, and tunes it if needed, on what it will really
get: sheets filled in by hand and scanned on a campus printer. 15 fictional
students, one sheet each: 01 to 10 filled in, each testing one thing; 11 to 14 handed
in empty; 15 not handed in.

## 1. Print

Print **`tests/scans/testbed_sheets.pdf`** (30 pages: 15 sheets, two-sided), on the
printer and settings you would use for a class: **two-sided, black and white, A4,
actual size (no "fit to page")**. Don't build the sheets again: the answer key in
`testbed_key.json` belongs to this PDF. (Running `make_testbed.py` again keeps them
and only rewrites this file and expected.json.)

## 2. Fill in

You need: {pens}. Each sheet names its pen.

Every sheet below says its pen and, per row, which printed letter to mark and how.
Rows are the printed question numbers, letters the printed letters above the
bubbles: each sheet has its own order, so the tables differ. Mark only what the
table says; the question text doesn't matter.

The kinds of mark:
{kinds}
"""

OUTRO = """

## 3. Scan

1. Put 14 sheets in one stack (all but Testbed 15), **in any order** (shuffle them).
   Remove staples. Testbed 13 goes in upside down, Testbed 14 folded and unfolded.
2. On a campus printer, scan the stack: **300 dpi, grayscale, PDF, two-sided**.
3. If you have time, scan the same stack once more in **black-and-white** (or "text")
   mode. That shows what the wrong setting does. This one is optional.

Note for me: which printer (model, where), the steps on its screen, and how the
file got off the printer (e-mail, USB, a folder). That fills in the *How to scan*
page in the site.

## 4. Hand over

Put the PDF here, with exactly this name:

    tests/scans/testbed_scan.pdf

and the optional black-and-white scan as `tests/scans/testbed_scan_bw.pdf`. Then
tell me. I'll read it, compare every row with `expected.json`, tune the reader if
it needs it, and pin the readings in a test (`golden.json`).

Keep the paper sheets until that's done, in case a row needs a second look.
"""

if __name__ == "__main__":
    import sys
    main(new_sheets="--new-sheets" in sys.argv)
