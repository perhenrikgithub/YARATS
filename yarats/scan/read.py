"""Read one sheet front from an image: sheet id (QR) and every answer row."""
from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np

from ..layout import Layout, load_layout
from ..sheet_ids import is_valid, normalise
from .fit import PX_PER_MM, Fit, alternative_maps, flatten
from .measure import Sampler
from .result import ScanError, SheetRead
from .rules import DEFAULT, Thresholds, bubble_states, classify_row, fit_letter, is_blank


def read_qr(flat: np.ndarray, lay: Layout) -> str:
    """The sheet id from the QR code on a flattened sheet."""
    x, y, s = lay.qr_box
    m = 3  # quiet zone in mm
    crop = flat[int((y - m) * PX_PER_MM):int((y + s + m) * PX_PER_MM),
                int((x - m) * PX_PER_MM):int((x + s + m) * PX_PER_MM)]
    text = ""
    # OpenCV's ArUco-based QR detector finds codes the classic one misses (about 1 in
    # 300 simulated scans failed with the classic one alone); the classic one stays as
    # a fallback. Each tries the crop, half size and slightly blurred.
    variants = (crop, cv2.resize(crop, None, fx=0.5, fy=0.5), cv2.GaussianBlur(crop, (3, 3), 0))
    for det in (cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()):
        for img in variants:
            text, _, _ = det.detectAndDecode(img)
            if text:
                break
        if text:
            break
    if not text:
        raise ScanError("sheet QR could not be read",
                        "The QR code couldn't be read. Pick the student whose sheet it is.")
    if not is_valid(text):
        raise ScanError(f"QR content {text!r} is not a valid YARATS sheet id",
                        "This doesn't look like a YARATS iRAT sheet.")
    return normalise(text)


def read_image(gray: np.ndarray, option_counts_for: Callable[[str], list[int] | None],
               sheet_id: str | None = None, layout: str | None = None,
               thresholds: Thresholds = DEFAULT) -> SheetRead:
    """Read one sheet front. `option_counts_for(sheet_id)` returns the bubbles
    per printed row for that sheet (from the answer key), or None if it is unknown.
    `layout` is the layout the sheets were printed with (the key's "layout")."""
    fit = flatten(gray, load_layout(layout))
    sid = normalise(sheet_id) if sheet_id else read_qr(fit.flat, load_layout(layout))
    counts = option_counts_for(sid)
    if counts is None:
        raise ScanError(f"sheet {sid} is not in the answer key",
                        "This sheet belongs to another RAT or was printed from a different key.")
    return read_rows(fit, sid, counts, layout, thresholds)


def read_rows(fit: Fit, sheet_id: str, counts: list[int], layout: str | None = None,
              thresholds: Thresholds = DEFAULT) -> SheetRead:
    """Measure and classify every answer row of a sheet that has been found
    (`flatten`) and identified. The markers and the QR code are in the same place in
    every layout, so a sheet can be found first and its layout looked up after."""
    lay = load_layout(layout)
    sampler = Sampler(fit.flat, lay)
    main = sampler.rows(counts)
    refits = [{p: fit_letter(bubble_states(d, thresholds)) for p, d in sampler.rows(counts, M).items()}
              for M in alternative_maps(fit)]            # same rows, sheet fitted differently
    rows = [classify_row(p, main[p], [o[p] for o in refits], thresholds) for p in main]
    return SheetRead(sheet_id, rows, fit.markers, layout, fit.flat,
                     blank=is_blank(list(main.values()), thresholds))


def read_sheet(gray: np.ndarray, option_counts: list[int], sheet_id: str | None = None,
               layout: str | None = None, thresholds: Thresholds = DEFAULT) -> SheetRead:
    """Read a sheet whose option counts are already known."""
    return read_image(gray, lambda _sid: option_counts, sheet_id, layout, thresholds)


def find_sheet_id(gray: np.ndarray) -> str:
    lay = load_layout()            # markers and QR are in the same place in every layout
    return read_qr(flatten(gray, lay).flat, lay)
