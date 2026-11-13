"""Prototype reader for a photographed iRAT sheet front (layout v1).

Steps: find the four ArUco frame markers -> homography to a flat mm grid ->
even out the lighting -> decode the sheet QR -> score every bubble -> classify rows.

Row rules (spec section 6):
    exactly one clearly filled bubble, nothing uncertain  -> automatic
    anything else                                         -> TA review
That includes a row with no marks at all: every student is expected to answer
every question, so an empty-looking row usually means a mark too faint to read
(a dot, a light pencil tick). The scanner never decides "blank" on its own;
the TA confirms it. A changed answer (solid old bubble + X in the new one)
likewise always reaches the TA, whether or not the student remembered the
Needs-manual-review bubble.

This is a prototype for testing the layout; thresholds need tuning on real scans.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from .layout import MARKER_IDS, load_layout
from .sheet_ids import is_valid, normalise

PX_PER_MM = 10                    # resolution of the flattened image
FILLED, UNCERTAIN = 0.45, 0.15    # darkness above the sheet's empty-bubble level
LETTERS = "ABCDE"

# Why a row went to the TA, shown in the review screen.
REASONS = {
    "empty": "No answer found. Look for a faint mark, or tap Blank",
    "faint": "Faint or unclear mark",
    "multiple": "More than one mark",
}


def review_reason(states: str | None) -> str:
    """Key of REASONS for a row the reader sent to review, from its bubble states."""
    if not states:
        return ""
    if "F" in states:
        return "multiple"
    return "faint" if "?" in states else "empty"


def classify(states: str) -> str:
    """A letter when exactly one bubble is clearly filled and nothing is uncertain,
    otherwise "review". Never "blank": only a TA decides that a row is blank."""
    if states.count("F") == 1 and "?" not in states:
        return LETTERS[states.index("F")]
    return "review"


class ScanError(RuntimeError):
    """A photo that can't be read. `hint` is a short instruction for the person scanning."""
    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


@dataclass
class RowRead:
    position: int
    states: str           # one char per bubble: F filled, ? uncertain, . empty
    result: str           # "A".."E" (automatic) or "review"
    scores: list[float] = field(default_factory=list)

    @property
    def reason(self) -> str:
        return review_reason(self.states) if self.result == "review" else ""


@dataclass
class SheetRead:
    sheet_id: str
    rows: list[RowRead]
    review_bubble: bool
    markers_found: int = 4
    flat: np.ndarray | None = field(default=None, repr=False)   # flattened, corrected scan block

    @property
    def needs_ta(self) -> list[int]:
        return [r.position for r in self.rows if r.result == "review"]


def _flatten(gray: np.ndarray) -> tuple[np.ndarray, int]:
    lay = load_layout()
    det = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50))
    corners, ids, _ = det.detectMarkers(gray)
    src, dst, found = [], [], set()
    for c, i in zip(corners, ids.flatten() if ids is not None else []):
        if int(i) not in MARKER_IDS or int(i) in found:
            continue
        found.add(int(i))
        left, top, size = lay.marker_box(MARKER_IDS[int(i)])
        for (u, v), (dx, dy) in zip(c[0], [(0, 0), (size, 0), (size, size), (0, size)]):
            src.append((u, v))
            dst.append(((left + dx) * PX_PER_MM, (top + dy) * PX_PER_MM))
    if len(found) < 3:
        raise ScanError(f"found {len(found)} of 4 corner markers",
                        "Get all four black corner squares in the photo, sheet flat, good light.")
    H, _ = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, 5.0)
    w = int((lay.mkR + lay.mk + 2) * PX_PER_MM)
    h = int((lay.mkB + lay.mk + 2) * PX_PER_MM)
    flat = cv2.warpPerspective(gray, H, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    # even out shadows and uneven light: estimate the paper's brightness with a
    # closing that removes the (small, dark) print and marks, then divide by it
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11 * PX_PER_MM + 1,) * 2)
    paper = cv2.GaussianBlur(cv2.morphologyEx(flat, cv2.MORPH_CLOSE, k), (0, 0), 3 * PX_PER_MM)
    flat = np.clip(flat.astype(float) / np.maximum(paper, 1) * 255, 0, 255).astype(np.uint8)
    return cv2.normalize(flat, None, 0, 255, cv2.NORM_MINMAX), len(found)


def _read_qr(flat: np.ndarray) -> str:
    lay = load_layout()
    x, y, s = lay.qr_box
    m = 3  # quiet zone in mm
    crop = flat[int((y - m) * PX_PER_MM):int((y + s + m) * PX_PER_MM),
                int((x - m) * PX_PER_MM):int((x + s + m) * PX_PER_MM)]
    det = cv2.QRCodeDetector()
    text = ""
    for img in (crop, cv2.resize(crop, None, fx=0.5, fy=0.5), cv2.GaussianBlur(crop, (3, 3), 0)):
        text, _, _ = det.detectAndDecode(img)
        if text:
            break
    if not text:
        raise ScanError("sheet QR could not be read",
                        "Hold the phone steady and make sure the QR code is sharp. "
                        "Or type the sheet ID printed beside it.")
    if not is_valid(text):
        raise ScanError(f"QR content {text!r} is not a valid YARATS sheet id",
                        "This doesn't look like a YARATS iRAT sheet.")
    return normalise(text)


def _darkness(flat: np.ndarray, x_mm: float, y_mm: float) -> float:
    r = load_layout().bubble_radius * 0.7 * PX_PER_MM     # inner disk, avoids the ring
    cx, cy, n = int(x_mm * PX_PER_MM), int(y_mm * PX_PER_MM), int(r) + 1
    patch = flat[cy - n:cy + n + 1, cx - n:cx + n + 1].astype(float)
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    return 1 - patch[(xx ** 2 + yy ** 2) <= r ** 2].mean() / 255


def read_photo(gray: np.ndarray, option_counts_for: Callable[[str], list[int] | None],
               sheet_id: str | None = None) -> SheetRead:
    """Read one photographed sheet. `option_counts_for(sheet_id)` returns the bubbles
    per printed row for that sheet (from the answer key), or None if it is unknown."""
    lay = load_layout()
    flat, n_markers = _flatten(gray)
    sid = normalise(sheet_id) if sheet_id else _read_qr(flat)
    counts = option_counts_for(sid)
    if counts is None:
        raise ScanError(f"sheet {sid} is not in the answer key",
                        "This sheet belongs to another RAT or was printed from a different key.")
    scores = {(p, k): _darkness(flat, *lay.bubble(p, k))
              for p, n in enumerate(counts, start=1) for k in range(n)}
    empty = float(np.median(list(scores.values())))     # most bubbles on a sheet are empty
    rows = []
    for p, n in enumerate(counts, start=1):
        s = [scores[(p, k)] - empty for k in range(n)]
        states = "".join("F" if v > FILLED else "?" if v > UNCERTAIN else "." for v in s)
        rows.append(RowRead(p, states, classify(states), [round(v, 3) for v in s]))
    review = _darkness(flat, *lay.review_bubble) - empty > FILLED
    return SheetRead(sid, rows, review, n_markers, flat)


def read_sheet(gray: np.ndarray, option_counts: list[int], sheet_id: str | None = None) -> SheetRead:
    """Read a sheet whose option counts are already known."""
    return read_photo(gray, lambda _sid: option_counts, sheet_id)


def find_sheet_id(gray: np.ndarray) -> str:
    return _read_qr(_flatten(gray)[0])


# ---- images for people -----------------------------------------------------
def block_overlay(read: SheetRead, option_counts: list[int]) -> np.ndarray:
    """The flattened scan block with what was detected: green = filled, orange = uncertain."""
    lay = load_layout()
    img = cv2.cvtColor(read.flat, cv2.COLOR_GRAY2BGR)
    r = int(lay.bubble_radius * PX_PER_MM) + 4
    colours = {"F": (60, 160, 40), "?": (0, 140, 255)}
    for row, n in zip(read.rows, option_counts):
        for k, st in enumerate(row.states[:n]):
            if st in colours:
                x, y = lay.bubble(row.position, k)
                cv2.circle(img, (int(x * PX_PER_MM), int(y * PX_PER_MM)), r, colours[st], 4)
        if row.result == "review":
            x, y = lay.bubble(row.position, 0)
            cv2.rectangle(img, (int((x - 9) * PX_PER_MM), int((y - 3.6) * PX_PER_MM)),
                          (int((x + 4 * lay.bubPitch + 14) * PX_PER_MM), int((y + 3.6) * PX_PER_MM)),
                          (0, 140, 255), 3)
    if read.review_bubble:
        x, y = lay.review_bubble
        cv2.circle(img, (int(x * PX_PER_MM), int(y * PX_PER_MM)), r, (60, 160, 40), 4)
    return img


def row_crop(read: SheetRead, position: int) -> np.ndarray:
    """One answer row, including the space right of it where a letter may be written."""
    lay = load_layout()
    x0, y = lay.bubble(position, 0)
    x1 = x0 + 4 * lay.bubPitch + 16
    crop = read.flat[int((y - 4.5) * PX_PER_MM):int((y + 4.5) * PX_PER_MM),
                     int((x0 - 9) * PX_PER_MM):int(x1 * PX_PER_MM)]
    return cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
