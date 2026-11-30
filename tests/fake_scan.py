"""Fill in and "scan" a sheets PDF downloaded from the site, to try the workflow
without paper and a printer.

    python -m tests.fake_scan sheets.pdf -o scans.pdf [--seed 1]

Each sheet's front gets an answer on every row (A to E, whatever the row has). One
sheet gets a changed answer or an empty row (flagged); with 3 or more students one
sheet is left out (not scanned), with 4 or more one is left blank, with 5 or more
one has a scuffed QR code (couldn't read), and with more, about one in five more is
flagged.
The pages are turned a little, some upside down, and shuffled, with the backs, as a
printer's feeder would scan them. Upload scans.pdf on the course page.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from yarats.layout import load_layout
from yarats.scan.fit import flatten
from yarats.scan.pdf import page_count
from yarats.scan.result import ScanError

from . import scan_sim as sim


def is_front(img: np.ndarray) -> bool:
    try:
        flatten(img, load_layout())
        return True
    except ScanError:
        return False


def option_counts(img: np.ndarray) -> list[int]:
    """Bubbles per printed row, from the rings on a clean (unscanned) front."""
    lay = load_layout()
    r = lay.bubble_radius * sim.PX
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    counts = []
    for pos in range(1, int(lay.maxQ) + 1):
        n = 0
        for k in range(5):
            x, y = sim.p(*lay.bubble(pos, k))
            ring = [img[int(y + r * np.sin(a)), int(x + r * np.cos(a))] for a in angles]
            if np.mean(ring) > 170:
                break
            n += 1
        if n == 0:
            break
        counts.append(n)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill in and scan a sheets PDF from the site")
    ap.add_argument("pdf", help="the sheets PDF downloaded from a RAT's page")
    ap.add_argument("-o", "--out", default="scans.pdf")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    rng = np.random.default_rng(a.seed)

    pages = [sim.render_page(Path(a.pdf), i) for i in range(1, page_count(a.pdf) + 1)]
    sheets: list[list[np.ndarray]] = []                 # per student: front first, then its other pages
    for img in pages:
        if is_front(img) or not sheets:
            sheets.append([img])
        else:
            sheets[-1].append(img)
    n = len(sheets)
    order = [int(i) for i in rng.permutation(n)]
    flagged = {order[0]}
    missing = order[1] if n >= 3 else None
    blank = order[2] if n >= 4 else None
    scuffed = order[3] if n >= 5 else None
    flagged |= set(order[4:4 + n // 5 - 1])
    out, summary = [], {"answered": 0, "flagged": 0}
    for i, (front, *rest) in enumerate(sheets):
        if i == missing:
            continue
        if i != blank:
            counts = option_counts(front)
            marks = {}
            if i in flagged:
                pick = int(rng.integers(1, len(counts) + 1))
                marks = {"change_rows": (pick,)} if rng.random() < 0.6 else {"skip_rows": (pick,)}
                summary["flagged"] += 1
            sim.answer_sheet(front, counts, rng, **marks)
            summary["answered"] += 1
        if i == scuffed:
            sim.blank_qr(front)
        for img in (front, *rest):
            out.append(sim.scanner_image(img, rng, angle=float(rng.uniform(-1.2, 1.2)),
                                         shift_mm=tuple(rng.uniform(-2, 2, 2)),
                                         upside_down=bool(rng.random() < 0.15)))
    out = [out[k] for k in rng.permutation(len(out))]
    Path(a.out).write_bytes(sim.scanner_pdf(out))
    done = [what for what, i in (("one student left out", missing), ("one blank sheet", blank),
                                 ("one scuffed QR code", scuffed)) if i is not None]
    print(f"{n} sheets in, {len(out)} pages out ({a.out}): "
          + ", ".join(done + [f"{summary['flagged']} with a changed answer or an empty row"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
