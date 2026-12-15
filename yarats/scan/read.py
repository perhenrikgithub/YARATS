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

HIRES = 20            # px per mm of the second look at a QR code (scan.fit.PX_PER_MM is 10)


def _decode(images) -> str:
    # OpenCV's ArUco-based QR detector finds codes the classic one misses (about 1 in
    # 300 simulated scans failed with the classic one alone); the classic one stays as
    # a fallback.
    for det in (cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()):
        for img in images:
            text, _, _ = det.detectAndDecode(img)
            if text:
                return text
    return ""


def qr_text(fit: Fit, lay: Layout, gray: np.ndarray | None = None) -> str:
    """The text of the QR code on a found sheet, as it is (a Y2 code's blob is
    case-sensitive). First from the flattened sheet: the crop, half size and slightly
    blurred. Then, given the scanned image `gray`, from a sharper crop made straight
    from it at HIRES: a Y2 code's modules are 0.4 mm, 4 pixels of the flat image."""
    x, y, s = lay.qr_box
    m = 3  # quiet zone in mm
    x0, y0, x1, y1 = x - m, y - m, x + s + m, y + s + m
    crop = fit.flat[int(y0 * PX_PER_MM):int(y1 * PX_PER_MM), int(x0 * PX_PER_MM):int(x1 * PX_PER_MM)]
    text = _decode((crop, cv2.resize(crop, None, fx=0.5, fy=0.5), cv2.GaussianBlur(crop, (3, 3), 0)))
    if not text and gray is not None:
        k = HIRES / PX_PER_MM
        M = np.array([[k, 0, -x0 * HIRES], [0, k, -y0 * HIRES], [0, 0, 1]]) @ fit.H
        sharp = cv2.warpPerspective(gray, M, (int((x1 - x0) * HIRES), int((y1 - y0) * HIRES)),
                                    flags=cv2.INTER_CUBIC, borderValue=255)
        text = _decode((sharp, cv2.GaussianBlur(sharp, (5, 5), 0)))
    if not text:
        raise ScanError("sheet QR could not be read",
                        "The QR code couldn't be read. Pick the student whose sheet it is.")
    if not is_valid(text):
        raise ScanError(f"QR content {text[:40]!r} is not a valid YARATS sheet id",
                        "This doesn't look like a YARATS iRAT sheet.")
    return text


def read_qr(fit: Fit, lay: Layout, gray: np.ndarray | None = None) -> str:
    """The sheet id from the QR code on a found sheet (qr_text)."""
    return normalise(qr_text(fit, lay, gray))


def read_image(gray: np.ndarray, option_counts_for: Callable[[str], list[int] | None],
               sheet_id: str | None = None, layout: str | None = None,
               thresholds: Thresholds = DEFAULT) -> SheetRead:
    """Read one sheet front. `option_counts_for(sheet_id)` returns the bubbles
    per printed row for that sheet (from the answer key), or None if it is unknown.
    `layout` is the layout the sheets were printed with (the key's "layout")."""
    fit = flatten(gray, load_layout(layout))
    sid = normalise(sheet_id) if sheet_id else read_qr(fit, load_layout(layout), gray)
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
    return read_qr(flatten(gray, lay), lay, gray)
