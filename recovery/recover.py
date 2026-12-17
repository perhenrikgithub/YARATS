"""iRAT scores from scanned sheets alone, without the site or its database: the
fallback when both the server and its backups are lost. How to run it, on the server
or on any computer with a copy of the code: README.md beside this file.

    python recovery/recover.py --out scores.csv scans/

Every sheet built since 2026-12-15 carries its own answer key in its QR code
(yarats/qrkey.py: "Y2"). Each scanned page is read as the site reads it (markers, QR,
bubbles: yarats.scan), its answer key opened, and the sheet scored with the scoring
it was printed with (adjustments made later in the site are not in the QR). No key
is needed; only sheets built 2026-12-15 to -17 were sealed with a site's own key,
read with --keys and that site's old data/qr_keys.json. Scan at 300 dpi, PDFs or
images (PNG, JPG, TIFF), any order, both sides or fronts only; give files, folders
(every scan in them) or patterns (scans/*.pdf, expanded here too, for shells that don't).

A script beside the package, not in it, so that it runs from a plain copy of the
repository: it puts the repository's root first on the import path. It needs the
scan extra's packages (pip install ".[scan]"); the production image has them.

Writes
    scores.csv             one row per sheet: course, semester, RAT number and date,
                           the student's login, score, max, status, the printed rows to
                           check by hand, the answer to each question (the option's
                           letter as written in the editor; "?" a row the reader isn't
                           sure of), then sheet id, file and page
    scores-unreadable.csv  the pages that are sheets but couldn't be scored (corner
                           markers or QR not readable, a sheet from before the QR held
                           its key, one sealed with a site's own key and no --keys),
                           for a TA to score by hand

Status: "ok"; "check" (rows the reader isn't sure of: an empty row, two marks, a
changed answer; the score counts only rows it is sure of, so look at the paper);
"blank" (no mark at all: 0); "duplicate" (the same sheet on two pages with different
readings, or two sheets for one student in one RAT: check which counts).
The tRAT is not here: the teams' scratches are only in the database.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from glob import glob
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "yarats" / "__init__.py").is_file():                # a copy of the repository
    sys.path.insert(0, str(ROOT))

from yarats.layout import LETTERS, load_layout  # noqa: E402
from yarats.qrkey import Keyring, QrKeyError, Record, open_blob  # noqa: E402
from yarats.sheet_ids import display, normalise, parse_qr  # noqa: E402

IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


@dataclass
class Sheet:
    """One scanned sheet, scored."""
    file: str
    page: int
    sheet_id: str
    record: Record
    answers: dict[int, str] = field(default_factory=dict)   # question place (0-based) -> letter, "?" or ""
    score: int = 0
    max_score: int = 0
    check: list[int] = field(default_factory=list)          # printed rows to look at
    blank: bool = False
    status: str = "ok"
    readings: tuple = ()                                    # the reader's results, to compare duplicates


@dataclass
class Unreadable:
    file: str
    page: int
    reason: str
    sheet_id: str = ""


def scan_files(args: list[str]) -> list[Path]:
    """The files to read: each argument a file, a folder (its scans, sorted) or a
    pattern such as scans/*.pdf. Something that is none of these is kept, so that
    reading it reports it."""
    out: list[Path] = []
    for a in args:
        path = Path(a)
        if path.is_dir():
            out += sorted(f for f in path.iterdir() if f.is_file() and f.suffix.lower() in IMAGES | {".pdf"})
        elif not path.exists() and any(c in a for c in "*?["):
            out += [Path(f) for f in sorted(glob(a))] or [path]
        else:
            out.append(path)
    return out


def pages(path: Path, dpi: int = 300) -> Iterator[tuple[int, object]]:
    """(page number, greyscale image) of a PDF or an image file."""
    import cv2
    if path.suffix.lower() in IMAGES:
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise OSError(f"{path}: not an image")
        yield 1, img
        return
    from yarats.scan.pdf import render_pages
    yield from enumerate(render_pages(path, dpi), start=1)


def score(sheet_id: str, rec: Record, read, file: str, page: int) -> Sheet:
    """A read sheet (scan.SheetRead) scored with the answer key from its QR."""
    out = Sheet(file, page, sheet_id, rec, blank=read.blank,
                readings=tuple(r.result for r in read.rows) + (read.blank,))
    for row, r in zip(rec.rows, read.rows):
        out.max_score += row.counts
        if read.blank:
            out.answers[row.question] = ""
        elif r.result in LETTERS[:len(row.order)]:
            option = row.option_of(LETTERS.index(r.result))
            out.answers[row.question] = LETTERS[option]
            out.score += int(row.counts and option in row.points)
        else:                                                   # "review": not sure, look at it
            out.answers[row.question] = "?"
            out.check.append(r.position)
    out.status = "blank" if read.blank else "check" if out.check else "ok"
    return out


def read_file(path: Path, ring: Keyring | None = None,
              dpi: int = 300) -> tuple[list[Sheet], list[Unreadable], int]:
    """Every page of one file: (scored sheets, pages that couldn't be, pages without a sheet)."""
    from yarats.scan.fit import flatten
    from yarats.scan.read import qr_text, read_rows
    from yarats.scan.result import ScanError
    lay = load_layout()                       # markers and QR are where they are in every layout
    sheets, bad, backs = [], [], 0
    for n, gray in pages(path, dpi):
        try:
            fit = flatten(gray, lay)
        except ScanError as e:
            if e.markers:
                bad.append(Unreadable(path.name, n, f"only {e.markers} of the 4 corner squares found"))
            else:
                backs += 1                    # a back side, or not a sheet
            continue
        try:
            text = qr_text(fit, lay, gray)
        except ScanError as e:
            bad.append(Unreadable(path.name, n, e.hint or str(e)))
            continue
        sid, blob = parse_qr(text)
        sid = normalise(sid)
        if blob is None:
            bad.append(Unreadable(path.name, n, "printed before the QR held the answer key: score it by hand "
                                                "or in the site", display(sid)))
            continue
        try:
            rec = open_blob(blob, sid, ring)
            read = read_rows(fit, sid, rec.option_counts, rec.layout)
        except (QrKeyError, ValueError) as e:
            bad.append(Unreadable(path.name, n, str(e), display(sid)))
            continue
        sheets.append(score(sid, rec, read, path.name, n))
    return sheets, bad, backs


def mark_duplicates(sheets: list[Sheet]) -> list[Sheet]:
    """One row per sheet: a sheet scanned twice with the same readings counts once;
    with different readings both stay, "duplicate". Two sheets of one student in one
    RAT (sheets built again) are both "duplicate" too."""
    seen: dict[str, Sheet] = {}
    out = []
    for s in sheets:
        first = seen.get(s.sheet_id)
        if first is not None and first.readings == s.readings:
            continue                                            # the same sheet scanned twice
        if first is not None:
            first.status = s.status = "duplicate"
        seen.setdefault(s.sheet_id, s)
        out.append(s)
    who = Counter(_student(s) for s in {s.sheet_id: s for s in out}.values())
    for s in out:
        if who[_student(s)] > 1:
            s.status = "duplicate"
    return out


def _student(s: Sheet) -> tuple:
    r = s.record
    return r.course_code, r.semester, r.rat_number, r.rat_date, r.login


def write(sheets: list[Sheet], bad: list[Unreadable], out: Path) -> Path:
    """scores.csv and, beside it, <name>-unreadable.csv. Returns the second's path."""
    width = max((len(s.record.rows) for s in sheets), default=0)
    sheets = sorted(sheets, key=lambda s: (s.record.course_code, s.record.semester, s.record.rat_number or 0,
                                           s.record.rat_date or "", s.record.login, s.file, s.page))
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["course", "semester", "rat", "date", "login", "score", "max", "status", "check_rows",
                    *[f"q{i}" for i in range(1, width + 1)], "sheet_id", "file", "page"])
        for s in sheets:
            r = s.record
            w.writerow([r.course_code, r.semester, r.rat_number or "", r.rat_date or "", _cell(r.login),
                        s.score, s.max_score, s.status, " ".join(map(str, s.check)),
                        *[s.answers.get(i, "") for i in range(width)],
                        display(s.sheet_id), _cell(s.file), s.page])
    other = out.with_name(f"{out.stem}-unreadable.csv")
    with other.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "page", "sheet_id", "reason"])
        for b in sorted(bad, key=lambda b: (b.file, b.page)):
            w.writerow([_cell(b.file), b.page, b.sheet_id, b.reason])
    return other


def _cell(text: str) -> str:
    """A spreadsheet runs a cell that starts with = + - @: such a text gets a ' first."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python recovery/recover.py",
                                description="iRAT scores from scanned sheets, without the site's database")
    p.add_argument("files", nargs="+", help="scanned PDFs or page images, or folders of them")
    p.add_argument("--keys", help="only for sheets built 2026-12-15 to -17: the site's old qr_keys.json")
    p.add_argument("--out", default="recovered-scores.csv", help="the CSV to write (default: %(default)s)")
    p.add_argument("--dpi", type=int, default=300, help="resolution PDF pages are read at (default: 300)")
    a = p.parse_args(argv)
    try:
        ring = Keyring.load(a.keys) if a.keys else None
    except QrKeyError as e:
        raise SystemExit(str(e)) from None
    files = scan_files(a.files)
    if not files:
        raise SystemExit("No scans there: give PDFs or images (PNG, JPG, TIFF), or a folder of them.")
    sheets, bad, backs = [], [], 0
    for path in files:
        print(f"Reading {path.name}", file=sys.stderr, flush=True)
        try:
            s, b, n = read_file(path, ring, a.dpi)
        except OSError as e:
            bad.append(Unreadable(path.name, 0, f"couldn't open the file: {e}"))
            continue
        sheets += s
        bad += b
        backs += n
    sheets = mark_duplicates(sheets)
    out = Path(a.out)
    other = write(sheets, bad, out)
    count = Counter(s.status for s in sheets)
    print(f"{len(sheets)} sheets scored ({', '.join(f'{n} {k}' for k, n in sorted(count.items()))}), "
          f"{len(bad)} pages to score by hand, {backs} pages without a sheet (back sides)\n"
          f"  {out}\n  {other}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
