"""Scan block geometry, read straight from yarats-irat.sty so the printed sheet
and the scanner can never disagree.

The .sty describes the current layout (its \\irat@layout number) between the lines
`% <scan-layout>` and `% </scan-layout>`; every \\def there is a field of Layout,
under the same name. Sheets printed with an older layout stay readable: LEGACY
lists how each one differs, and the answer key records which layout its sheets
were printed with.

All positions are in mm from the page's top-left corner, y downward.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, fields, replace
from functools import cache

from . import STY_PATH

# Printed option letters, left to right (a row has at most 5 bubbles)
LETTERS = "ABCDE"

# ArUco DICT_4X4_50 marker id -> corner name
MARKER_IDS = {0: "TL", 1: "TR", 2: "BR", 3: "BL"}

# Older layouts: the constants that differ from the current .sty.
#   v1: 3 mm gap after the 5th row of each grid column (and a Needs-manual-review
#       bubble, which is no longer read).
LEGACY = {"v1": {"groupGap": 3.0}}


@dataclass(frozen=True)
class Layout:
    """Field names are those of the .sty (\\irat@<name>)."""
    layout: float           # layout version number
    mk: float               # marker size
    mkL: float              # marker left edges (left / right markers)
    mkR: float
    mkT: float              # marker top edges (top / bottom markers)
    mkB: float
    rowsPerCol: float       # answer rows per grid column
    maxQ: float             # most questions a sheet can hold
    headY: float            # option letters above each grid column
    rowTop: float           # centre of the first row
    rowPitch: float
    groupGap: float         # extra gap after the 5th row of a column (v1: 3, v2: 0)
    colPitch: float         # offset of grid column 2
    numRight: float         # right edge of the row numbers
    bubX: float             # centre of bubble A, grid column 1
    bubPitch: float
    bubR: float             # bubble radius
    qrX: float
    qrY: float
    qrSize: float
    bodyTop: float          # questions start here (not read by the scanner)

    def marker_box(self, corner: str) -> tuple[float, float, float]:
        """(left, top, size) of the marker at TL/TR/BR/BL."""
        left = self.mkL if corner in ("TL", "BL") else self.mkR
        top = self.mkT if corner in ("TL", "TR") else self.mkB
        return left, top, self.mk

    def bubble(self, position: int, option: int) -> tuple[float, float]:
        """Centre of the bubble for printed question `position` (1-based) and
        printed option `option` (0 = A)."""
        col, row = divmod(position - 1, int(self.rowsPerCol))
        y = self.rowTop + row * self.rowPitch + (self.groupGap if row > 4 else 0)
        x = self.bubX + col * self.colPitch + option * self.bubPitch
        return x, y

    @property
    def qr_box(self) -> tuple[float, float, float]:
        return self.qrX, self.qrY, self.qrSize

    @property
    def bubble_radius(self) -> float:
        return self.bubR

    @property
    def max_questions(self) -> int:
        return int(self.maxQ)

    @property
    def version(self) -> str:
        return f"v{int(self.layout)}"


def parse_sty(text: str) -> Layout:
    """The Layout described by the scan-layout block of a .sty file."""
    m = re.search(r"^% <scan-layout>$(.*?)^% </scan-layout>$", text, re.S | re.M)
    if not m:
        raise RuntimeError(f"{STY_PATH.name}: no '% <scan-layout>' ... '% </scan-layout>' block")
    consts = {k: float(v) for k, v in re.findall(r"\\def\\irat@(\w+)\{(-?[\d.]+)\}", m.group(1))}
    names = {f.name for f in fields(Layout)}
    if unknown := consts.keys() - names:
        raise RuntimeError(f"{STY_PATH.name}: scan-layout constants not in Layout: {sorted(unknown)}")
    if missing := names - consts.keys():
        raise RuntimeError(f"{STY_PATH.name}: scan-layout constants missing: {sorted(missing)}")
    return Layout(**consts)


@cache
def _current() -> Layout:
    return parse_sty(STY_PATH.read_text(encoding="utf-8"))


@cache
def load_layout(version: str | None = None) -> Layout:
    """The current layout, or an older one by name ("v1") for sheets printed with it."""
    current = _current()
    if version in (None, current.version):
        return current
    if version not in LEGACY:
        raise ValueError(f"unknown sheet layout {version!r} (this version reads "
                         f"{', '.join(sorted([current.version, *LEGACY]))})")
    return replace(current, **LEGACY[version], layout=float(version[1:]))
