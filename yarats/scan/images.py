"""Images for the TA: the scan block with what was detected, and one row at a time."""
from __future__ import annotations

import cv2
import numpy as np

from ..layout import load_layout
from .fit import PX_PER_MM
from .result import SheetRead

GREEN, ORANGE = (60, 160, 40), (0, 140, 255)      # BGR


def block_overlay(read: SheetRead, option_counts: list[int]) -> np.ndarray:
    """The flattened scan block with what was detected: green = filled, orange = uncertain,
    orange box = row sent to the TA."""
    lay = load_layout(read.layout)
    img = cv2.cvtColor(read.flat, cv2.COLOR_GRAY2BGR)
    r = int(lay.bubble_radius * PX_PER_MM) + 4
    colours = {"F": GREEN, "?": ORANGE}
    for row, n in zip(read.rows, option_counts):
        for k, st in enumerate(row.states[:n]):
            if st in colours:
                x, y = lay.bubble(row.position, k)
                cv2.circle(img, (int(x * PX_PER_MM), int(y * PX_PER_MM)), r, colours[st], 4)
        if row.result == "review":
            x, y = lay.bubble(row.position, 0)
            cv2.rectangle(img, (int((x - 9) * PX_PER_MM), int((y - 3.6) * PX_PER_MM)),
                          (int((x + 4 * lay.bubPitch + 14) * PX_PER_MM), int((y + 3.6) * PX_PER_MM)),
                          ORANGE, 3)
    return img


def row_crop(read: SheetRead, position: int) -> np.ndarray:
    """One answer row, including the space right of it where a letter may be written."""
    lay = load_layout(read.layout)
    x0, y = lay.bubble(position, 0)
    x1 = x0 + 4 * lay.bubPitch + 16
    crop = read.flat[int((y - 4.5) * PX_PER_MM):int((y + 4.5) * PX_PER_MM),
                     int((x0 - 9) * PX_PER_MM):int(x1 * PX_PER_MM)]
    return cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
