"""Scan block geometry (layout v1), read straight from yarats-irat.sty so the
printed sheet and the scanner can never disagree.

All positions are in mm from the page's top-left corner, y downward.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from . import STY_PATH

# ArUco DICT_4X4_50 marker id -> corner name
MARKER_IDS = {0: "TL", 1: "TR", 2: "BR", 3: "BL"}


@dataclass(frozen=True)
class Layout:
    c: dict[str, float]

    def __getattr__(self, name):
        try:
            return self.c[name]
        except KeyError:
            raise AttributeError(name) from None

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
    def review_bubble(self) -> tuple[float, float]:
        return self.revX, self.revY

    @property
    def qr_box(self) -> tuple[float, float, float]:
        return self.qrX, self.qrY, self.qrSize

    @property
    def bubble_radius(self) -> float:
        return self.bubR


@lru_cache(maxsize=1)
def load_layout() -> Layout:
    text = STY_PATH.read_text(encoding="utf-8")
    consts = {m.group(1): float(m.group(2))
              for m in re.finditer(r"\\def\\irat@(\w+)\{(-?[\d.]+)\}", text)}
    needed = {"mk", "mkL", "mkR", "mkT", "mkB", "rowsPerCol", "maxQ", "rowTop", "rowPitch",
              "groupGap", "colPitch", "bubX", "bubPitch", "bubR", "revX", "revY",
              "qrX", "qrY", "qrSize"}
    missing = needed - consts.keys()
    if missing:
        raise RuntimeError(f"layout constants missing from {STY_PATH.name}: {sorted(missing)}")
    return Layout(consts)
