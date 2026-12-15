"""Read a PDF of scanned sheets (a stack fed through a printer's scanner).

Every page gets one outcome:
    sheet       a sheet front, read; `read` holds its rows (and `blank`)
    no_sheet    no corner markers at all: the back of a sheet in a two-sided scan,
                or something that isn't a sheet
    unreadable  some markers but not three, or no usable QR code: the TA picks the
                student from the page image and reviews it
    unknown     a valid sheet id that the lookup doesn't know (another RAT, or
                sheets printed from a different key)
Page order and orientation don't matter: the markers say which corner is which,
and the QR code says whose sheet it is. A sheet found on more than one page is
reported by `duplicates()`; what to do about it is the caller's choice.

    python -m yarats.scan.pdf scans.pdf --key out/<rat id>_key.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..key import AnswerKey
from ..layout import load_layout
from ..sheet_ids import display
from .fit import flatten
from .read import read_qr, read_rows
from .result import ScanError, SheetRead
from .rules import DEFAULT, Thresholds

DPI = 300            # pages are rendered at this resolution, whatever the scanner used
MAX_PIXELS = 36_000_000   # a page larger than A2 at 300 dpi is rendered smaller (A4: 8.7 million)

SHEET, NO_SHEET, UNREADABLE, UNKNOWN = "sheet", "no_sheet", "unreadable", "unknown"

# sheet id -> (bubbles per printed row, sheet layout), or None for an unknown sheet
Lookup = Callable[[str], "tuple[list[int], str | None] | None"]


@dataclass
class PageRead:
    page: int                         # 1-based page number in the PDF
    outcome: str                      # SHEET, NO_SHEET, UNREADABLE or UNKNOWN
    sheet_id: str | None = None       # known for SHEET and UNKNOWN
    read: SheetRead | None = None     # for SHEET
    markers: int = 0                  # corner markers found
    message: str = ""                 # why a page couldn't be read
    image: np.ndarray | None = field(default=None, repr=False)   # the page, grayscale


def page_count(pdf: bytes | str | Path) -> int:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        return len(doc)
    finally:
        doc.close()


def render_pages(pdf: bytes | str | Path, dpi: int = DPI, start: int = 0) -> Iterator[np.ndarray]:
    """Each page from index `start` on, as a grayscale image, one at a time (a 300 dpi
    A4 page is ~9 MB). A page so large that it would take more than MAX_PIXELS is
    rendered at a lower resolution (it won't be a sheet anyway), so a PDF claiming a
    huge page can't use up the memory."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        for i in range(start, len(doc)):
            page = doc[i]
            w, h = page.get_size()
            scale = min(dpi / 72, (MAX_PIXELS / max(w * h, 1)) ** 0.5)
            bitmap = page.render(scale=scale, grayscale=True)
            yield bitmap.to_numpy().copy()
            bitmap.close()
            page.close()
    finally:
        doc.close()


def read_page(gray: np.ndarray, lookup: Lookup, page: int = 1,
              thresholds: Thresholds = DEFAULT) -> PageRead:
    """Read one page. Its outcome says what kind of page it was."""
    try:
        fit = flatten(gray, load_layout())     # markers and QR: the same in every layout
    except ScanError as e:
        if not e.markers:
            return PageRead(page, NO_SHEET, image=gray)
        return PageRead(page, UNREADABLE, markers=e.markers, message=str(e), image=gray)
    try:
        sid = read_qr(fit, load_layout(), gray)
    except ScanError as e:
        return PageRead(page, UNREADABLE, markers=fit.markers, message=str(e), image=gray)
    known = lookup(sid)
    if known is None:
        return PageRead(page, UNKNOWN, sid, markers=fit.markers,
                        message=f"sheet {display(sid)} is not in any answer key", image=gray)
    counts, layout = known
    read = read_rows(fit, sid, counts, layout, thresholds)
    return PageRead(page, SHEET, sid, read, fit.markers, image=gray)


def read_pdf(pdf: bytes | str | Path, lookup: Lookup, dpi: int = DPI,
             thresholds: Thresholds = DEFAULT, start: int = 0) -> Iterator[PageRead]:
    """Read every page from index `start` on, in order, one at a time (so a caller
    can show progress, or carry on after a restart)."""
    for n, gray in enumerate(render_pages(pdf, dpi, start), start=start + 1):
        yield read_page(gray, lookup, n, thresholds)


def key_lookup(*keys: AnswerKey) -> Lookup:
    """A lookup over one or more answer keys (each with its own layout)."""
    table = {s.sheet_id: (s.option_counts, k.layout) for k in keys for s in k.sheets}
    return table.get


def duplicates(pages: list[PageRead]) -> dict[str, list[int]]:
    """Sheet id -> its pages, for every sheet found on more than one page."""
    seen: dict[str, list[int]] = {}
    for p in pages:
        if p.outcome == SHEET:
            seen.setdefault(p.sheet_id, []).append(p.page)
    return {sid: ps for sid, ps in seen.items() if len(ps) > 1}


def same_answers(a: SheetRead, b: SheetRead) -> bool:
    """Two reads of one sheet that agree on every row (a sheet scanned twice)."""
    return [r.result for r in a.rows] == [r.result for r in b.rows] and a.blank == b.blank


def sheet_status(read: SheetRead) -> str:
    """"blank", "flagged" (rows for the TA) or "clean"."""
    if read.blank:
        return "blank"
    return "flagged" if read.needs_ta else "clean"


def summary(pages: list[PageRead], key: AnswerKey | None = None) -> dict:
    """What a TA would see after an upload, as plain data (also the --json output)."""
    out = {"pages": len(pages), "sheets": {"clean": [], "flagged": [], "blank": []},
           "no_sheet": [], "unreadable": [], "unknown": [], "duplicates": duplicates(pages)}
    for p in pages:
        if p.outcome == SHEET:
            status = sheet_status(p.read)
            out["sheets"][status].append({"page": p.page, "sheet_id": p.sheet_id,
                                          "flagged_rows": p.read.needs_ta if status == "flagged" else []})
        else:
            out[p.outcome].append({"page": p.page, "sheet_id": p.sheet_id, "markers": p.markers,
                                   "message": p.message})
    if key is not None:
        found = {p.sheet_id for p in pages if p.outcome == SHEET}
        out["not_scanned"] = [s.sheet_id for s in key.sheets if s.sheet_id not in found]
    return out


def _report(s: dict, key: AnswerKey) -> str:
    def who(sid: str) -> str:
        sheet = key.get(sid)
        team = f", team {sheet.student.team}" if sheet and sheet.student.team else ""
        return f"{sheet.student.name}{team}" if sheet else display(sid)

    lines = [f"{s['pages']} pages"]
    for name, label in (("flagged", "Flagged"), ("clean", "Clean"), ("blank", "Blank")):
        items = s["sheets"][name]
        lines.append(f"\n{label}: {len(items)}")
        for it in sorted(items, key=lambda it: who(it["sheet_id"])):
            rows = f"  rows {', '.join(map(str, it['flagged_rows']))}" if it["flagged_rows"] else ""
            lines.append(f"  p{it['page']:<4} {who(it['sheet_id'])}{rows}")
    for name, label in (("unreadable", "Couldn't read"), ("unknown", "Not in this answer key")):
        if s[name]:
            lines.append(f"\n{label}: {len(s[name])}")
            lines += [f"  p{it['page']:<4} {it['message']}" for it in s[name]]
    if s["no_sheet"]:
        backs = ", ".join(str(it["page"]) for it in s["no_sheet"])
        lines.append(f"\nPages without a sheet (back sides): {backs}")
    if s["duplicates"]:
        lines.append("\nScanned more than once:")
        lines += [f"  {who(sid)}: pages {', '.join(map(str, ps))}" for sid, ps in s["duplicates"].items()]
    if s.get("not_scanned"):
        lines.append(f"\nNot scanned: {len(s['not_scanned'])}")
        lines += [f"  {who(sid)}" for sid in sorted(s["not_scanned"], key=who)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read a PDF of scanned iRAT sheets")
    ap.add_argument("pdf", help="the scanned PDF")
    ap.add_argument("--key", required=True, help="answer key built with the printed sheets")
    ap.add_argument("--json", metavar="FILE", help="also write the summary as JSON")
    a = ap.parse_args(argv)
    key = AnswerKey.load(a.key)
    lookup = key_lookup(key)
    total = page_count(a.pdf)
    pages = []
    for p in read_pdf(a.pdf, lookup):
        p.image = None                                   # keep memory flat on long scans
        pages.append(p)
        print(f"\rReading page {p.page} of {total}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    s = summary(pages, key)
    print(_report(s, key))
    if a.json:
        Path(a.json).write_text(json.dumps(s, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
