"""What a read returns, and the error for a photo that can't be read."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


class ScanError(RuntimeError):
    """A photo that can't be read. `hint` is a short instruction for the person scanning."""

    def __init__(self, message: str, hint: str = "", markers: int | None = None):
        super().__init__(message)
        self.hint = hint
        self.markers = markers        # corner markers found, when the fit is what failed


@dataclass
class RowRead:
    position: int
    states: str           # one char per bubble: F filled, ? uncertain, . empty
    result: str           # "A".."E" (automatic) or "review"
    scores: list[float] = field(default_factory=list)   # darkness above the empty level
    reason: str = ""      # for a row sent to the TA: a key of rules.REASONS


@dataclass
class SheetRead:
    sheet_id: str
    rows: list[RowRead]
    markers_found: int = 4
    layout: str | None = None     # sheet layout ("v1", "v2"); None = current
    flat: np.ndarray | None = field(default=None, repr=False)   # flattened, corrected scan block
    blank: bool = False           # no mark anywhere on the sheet (rules.is_blank): scores 0

    @property
    def needs_ta(self) -> list[int]:
        return [r.position for r in self.rows if r.result == "review"]
