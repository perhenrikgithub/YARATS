"""Read a scanned iRAT sheet front (layouts v1 and v2).

Steps: find the four ArUco frame markers -> homography to a flat mm grid ->
even out the lighting -> decode the sheet QR -> measure every bubble -> classify
rows (rules.py explains the rules).

    fit.py       markers, homography, light correction, three-marker re-fits
    measure.py   bubble darkness relative to the sheet's empty level
    rules.py     thresholds, bubble states, row classification, review reasons
    read.py      read_image / read_rows / read_sheet / find_sheet_id / qr_text
    pdf.py       a PDF of scanned pages: one outcome per page (yarats-scan-pdf)
    images.py    overlay and row crops shown to the TA
    calibrate.py report on hand-filled, scanned sheets in tests/scans (python -m yarats.scan.calibrate)
"""
from .images import block_overlay, row_crop
from .read import find_sheet_id, qr_text, read_image, read_rows, read_sheet
from .result import RowRead, ScanError, SheetRead
from .rules import DEFAULT, REASONS, Thresholds, is_blank, review_reason

__all__ = ["DEFAULT", "REASONS", "RowRead", "ScanError", "SheetRead", "Thresholds", "block_overlay",
           "find_sheet_id", "is_blank", "qr_text", "read_image", "read_rows", "read_sheet", "review_reason",
           "row_crop"]
