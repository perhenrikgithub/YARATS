"""Canvas without the API: the CSV files a lecturer exports and imports by hand.

Two exports go in:
    gradebook   Grades > Export > "Export Entire Gradebook (.csv)". Columns
                Student, ID, SIS Login ID, Section (some institutions add SIS User
                ID), then one column per assignment named "<name> (<assignment id>)",
                then read-only totals. Row 2 can hold the posting policy ("Manual
                Posting"), row 3 the points possible; then one row per student.
    groups      People > Groups > the group set > Import > "Download Course Roster
                CSV": name, canvas_user_id, login_id, sections, group_name,
                canvas_group_id (user_id too where an SIS is used). Students with
                no group have an empty group_name.
One file comes out:
    upload      Grades > Import accepts it: the gradebook's own identity columns,
                one column per assignment ("<name> (<id>)"), a Points Possible row,
                and one row per student who has a score. Students without a score
                are left out rather than given a blank cell, so an import can never
                clear a grade. Canvas shows every change before it saves.

Students are matched on the Canvas user id (ID / canvas_user_id), never on the name.

    python -m yarats.canvas upload --gradebook export.csv --assignment "Individual Quiz Unit 3" \\
        --results irat_results.csv -o canvas_upload.csv
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .ratfile import RatFileError, Student

IDENTITY = ("Student", "ID", "SIS User ID", "SIS Login ID", "Integration ID", "Root Account", "Section")
ASSIGNMENT = re.compile(r"^(?P<name>.*\S)\s*\((?P<id>\d+)\)$")
NUMBERED_GROUP = re.compile(r"(?i)^\s*(?:team|group|gruppe|lag)\s*(\d+)\s*$")


@dataclass
class Assignment:
    name: str
    id: str
    points_possible: float | None

    @property
    def header(self) -> str:
        return f"{self.name} ({self.id})"


@dataclass
class GradebookStudent:
    row: dict[str, str]                       # the identity columns as exported
    scores: dict[str, float | None] = field(default_factory=dict)   # assignment id -> score

    @property
    def canvas_id(self) -> str:
        return self.row["ID"]


@dataclass
class Gradebook:
    identity: list[str]                       # identity column headers, in export order
    assignments: list[Assignment]
    students: list[GradebookStudent]

    def assignment(self, name_or_id: str) -> Assignment:
        """By id, by exact name, or by a unique case-insensitive part of the name."""
        key = name_or_id.strip()
        for a in self.assignments:
            if key in (a.id, a.name, a.header):
                return a
        hits = [a for a in self.assignments if key.lower() in a.name.lower()]
        if len(hits) == 1:
            return hits[0]
        names = ", ".join(a.header for a in (hits or self.assignments))
        raise RatFileError(f"gradebook: {'several' if hits else 'no'} assignments match {key!r}: {names}")

    def by_canvas_id(self) -> dict[str, GradebookStudent]:
        return {s.canvas_id: s for s in self.students}


def _rows(path: str | Path) -> list[list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:      # Excel adds a BOM
        try:
            return list(csv.reader(f))
        except csv.Error as e:                                    # a cell of more than 128 KB
            raise RatFileError(f"not a CSV file that can be read ({e})") from e


def _number(text: str) -> float | None:
    text = text.strip()
    if not text or text.startswith("("):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def read_gradebook(path: str | Path) -> Gradebook:
    rows = _rows(path)
    if not rows or rows[0][:1] != ["Student"]:
        raise RatFileError(f"{path}: not a Canvas gradebook export (first column must be 'Student')")
    header = rows[0]
    identity = [h for h in header if h in IDENTITY]
    if "ID" not in identity:
        raise RatFileError(f"{path}: the gradebook export has no 'ID' column")
    columns = {i: ASSIGNMENT.match(h) for i, h in enumerate(header)}
    assignments = {i: Assignment(m["name"], m["id"], None) for i, m in columns.items() if m}
    students = []
    for row in rows[1:]:
        cells = dict(zip(header, row))
        first = (row[0] if row else "").strip()
        if first == "Points Possible":
            for i, a in assignments.items():
                a.points_possible = _number(row[i]) if i < len(row) else None
            continue
        if not cells.get("ID", "").strip():               # posting-policy row, blank lines
            continue
        s = GradebookStudent({h: cells.get(h, "") for h in identity})
        s.scores = {a.id: _number(row[i]) if i < len(row) else None for i, a in assignments.items()}
        students.append(s)
    return Gradebook(identity, list(assignments.values()), students)


@dataclass
class GroupMember:
    canvas_id: str
    name: str                                 # as Canvas exports it: "Last, First"
    login: str
    sections: str
    group: str | None


def read_groups(path: str | Path) -> list[GroupMember]:
    rows = _rows(path)
    if not rows or "canvas_user_id" not in rows[0]:
        raise RatFileError(f"{path}: not a Canvas group roster (no 'canvas_user_id' column)")
    header = rows[0]
    out = []
    for row in rows[1:]:
        c = {k: v.strip() for k, v in zip(header, row)}
        if not c.get("canvas_user_id"):
            continue
        out.append(GroupMember(c["canvas_user_id"], c.get("name", ""), c.get("login_id", ""),
                               c.get("sections", ""), c.get("group_name") or None))
    return out


def display_name(sortable: str) -> str:
    """Canvas's "Last, First" as "First Last"; other forms are kept."""
    last, sep, first = sortable.partition(",")
    return f"{first.strip()} {last.strip()}" if sep and first.strip() else sortable.strip()


def team_of(group: str | None) -> str | None:
    """"Team 3" -> "3" (sheets sort and print teams by number); other names are kept."""
    if not group:
        return None
    m = NUMBERED_GROUP.match(group)
    return m.group(1) if m else group


def roster_from_groups(path: str | Path) -> list[Student]:
    """Students for printing sheets, from the group roster export. The student's id
    is the Canvas user id (what the upload is matched on); student_no holds the
    login name without the domain, shown to staff in the site but never printed."""
    students = [Student(m.canvas_id, display_name(m.name), m.login.split("@")[0], team_of(m.group))
                for m in read_groups(path)]
    ids = [s.id for s in students]
    if len(set(ids)) != len(ids):
        raise RatFileError(f"{path}: a canvas_user_id appears twice")
    return students


@dataclass
class UploadReport:
    written: int
    not_in_gradebook: list[str]               # canvas ids with a score but no gradebook row
    without_score: int                        # gradebook students left out


def write_upload(gradebook: Gradebook, columns: list[tuple[Assignment, dict[str, float]]],
                 path: str | Path) -> UploadReport:
    """columns: per assignment, canvas user id -> points (on that assignment's scale)."""
    known = gradebook.by_canvas_id()
    scored = {cid for _, scores in columns for cid in scores}
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(gradebook.identity + [a.header for a, _ in columns])
        w.writerow(["    Points Possible"] + [""] * (len(gradebook.identity) - 1)
                   + [_fmt(a.points_possible) for a, _ in columns])
        written = 0
        for s in gradebook.students:
            if s.canvas_id not in scored:
                continue
            w.writerow([s.row[h] for h in gradebook.identity]
                       + [_fmt(scores.get(s.canvas_id)) for _, scores in columns])
            written += 1
    return UploadReport(written, sorted(scored - known.keys()), len(known) - written)


def _fmt(v: float | None) -> str:
    return "" if v is None else f"{v:.2f}"


def scores_from_results(path: str | Path, points_possible: float) -> dict[str, float]:
    """YARATS results CSV (Sheets page > Download results) -> canvas id -> points
    scaled to the assignment. Only confirmed sheets count."""
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("status") == "done" and r.get("irat_points") not in (None, ""):
                out[r["student_id"]] = float(r["irat_points"]) / float(r["irat_max"]) * points_possible
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Canvas gradebook CSV files")
    sub = p.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("upload", help="write a file for Grades > Import")
    up.add_argument("--gradebook", required=True, help="Canvas gradebook export (.csv)")
    up.add_argument("--assignment", required=True, help="column to fill: id, name or a unique part of it")
    up.add_argument("--results", required=True, help="YARATS results CSV (Download results)")
    up.add_argument("-o", "--out", required=True)
    ls = sub.add_parser("columns", help="list the gradebook's assignment columns")
    ls.add_argument("gradebook")
    a = p.parse_args(argv)
    gb = read_gradebook(a.gradebook)
    if a.cmd == "columns":
        for x in gb.assignments:
            print(f"{x.id:>8}  {x.name}  ({_fmt(x.points_possible) or '?'} points)")
        return 0
    target = gb.assignment(a.assignment)
    if target.points_possible is None:
        raise SystemExit(f"{target.header}: no Points Possible in the export")
    rep = write_upload(gb, [(target, scores_from_results(a.results, target.points_possible))], a.out)
    print(f"{a.out}: {rep.written} students for {target.header}, "
          f"and {rep.without_score} without a confirmed sheet left out")
    if rep.not_in_gradebook:
        print("not in the gradebook (check the roster):", ", ".join(rep.not_in_gradebook), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
