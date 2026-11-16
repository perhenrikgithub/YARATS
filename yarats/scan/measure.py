"""Bubble darkness: how much darker a bubble's centre is than the sheet's empty bubbles."""
from __future__ import annotations

from collections.abc import Callable

import numpy as np

from ..layout import Layout
from .fit import PX_PER_MM, map_mm

INNER = 0.7          # sample the inner disk (0.7 x radius), which avoids the printed ring
EMPTY_PERCENTILE = 25
# The empty-bubble level is the 25th percentile of all bubbles, not the median. With
# changed answers (a fill + an X per row) half the bubbles can be marked, and the
# median then lands on marks and makes every X look too light.


class Sampler:
    """Measures bubbles on one flattened sheet with one layout."""

    def __init__(self, flat: np.ndarray, lay: Layout):
        self.flat, self.lay = flat, lay
        r = lay.bubble_radius * INNER * PX_PER_MM
        self.n = int(r) + 1
        yy, xx = np.mgrid[-self.n:self.n + 1, -self.n:self.n + 1]
        self.disk = (xx ** 2 + yy ** 2) <= r ** 2

    def darkness(self, x_mm: float, y_mm: float) -> float:
        """0 = white paper, 1 = black, averaged over the bubble's inner disk."""
        cx, cy, n = int(x_mm * PX_PER_MM), int(y_mm * PX_PER_MM), self.n
        patch = self.flat[cy - n:cy + n + 1, cx - n:cx + n + 1].astype(float)
        return 1 - patch[self.disk].mean() / 255

    def rows(self, counts: list[int], M: np.ndarray | None = None) -> dict[int, list[float]]:
        """Darkness above the empty level for every bubble, per printed row. With M
        (from fit.alternative_maps) the bubbles are sampled through that re-fit."""
        where: Callable = (lambda x, y: (x, y)) if M is None else (lambda x, y: map_mm(M, x, y))
        raw = {(p, k): self.darkness(*where(*self.lay.bubble(p, k)))
               for p, n in enumerate(counts, start=1) for k in range(n)}
        empty = float(np.percentile(list(raw.values()), EMPTY_PERCENTILE))
        return {p: [raw[(p, k)] - empty for k in range(n)] for p, n in enumerate(counts, start=1)}
