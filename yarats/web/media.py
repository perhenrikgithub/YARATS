"""Scan images on disk: the scanned page, the overlay and one crop per row.

Names are <sheet id>-<8 hex>[_overlay|_row<n>].jpg; the part before the suffix is
the scan's "prefix", stored with the scan. A page of an upload that holds no
readable sheet is saved alone as page-<upload>-<page>-<8 hex>.jpg. All of a RAT's
images are deleted when the RAT is closed.
"""
from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import cv2

from ..scan import SheetRead, block_overlay, row_crop

NAME = re.compile(r"^([0-9A-Z]{9}-[0-9a-f]{8}(_overlay|_row\d{1,2})?|page-\d+-\d+-[0-9a-f]{8})\.jpg$")
PAGE_WIDTH = 1240             # px for a stored A4 page (150 dpi): enough to read a name or a mark


class Media:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def url(prefix: str, part: str = "") -> str:
        """part: "" (the page), "overlay" or "row<n>"."""
        return f"/media/{prefix}{'_' + part if part else ''}.jpg"

    def save_scan(self, raw: bytes, read: SheetRead, option_counts: list[int]) -> str:
        """Write the page (JPEG bytes), the overlay and the row crops; returns the prefix."""
        prefix = f"{read.sheet_id}-{uuid4().hex[:8]}"
        (self.folder / f"{prefix}.jpg").write_bytes(raw)
        cv2.imwrite(str(self.folder / f"{prefix}_overlay.jpg"), block_overlay(read, option_counts),
                    [cv2.IMWRITE_JPEG_QUALITY, 80])
        for row in read.rows:
            cv2.imwrite(str(self.folder / f"{prefix}_row{row.position}.jpg"), row_crop(read, row.position),
                        [cv2.IMWRITE_JPEG_QUALITY, 85])
        return prefix

    def save_page(self, upload_id: int, page: int, gray) -> str:
        """A page that holds no readable sheet; returns its prefix."""
        prefix = f"page-{upload_id}-{page}-{uuid4().hex[:8]}"
        (self.folder / f"{prefix}.jpg").write_bytes(page_jpeg(gray))
        return prefix

    def path(self, name: str) -> Path | None:
        """The file for a /media/<name> request, or None (bad name or no such file)."""
        p = self.folder / name
        return p if NAME.match(name) and p.is_file() else None

    def delete(self, prefix: str) -> None:
        """One saved page (page-…) or one scan's files (<sheet id>-<hex>…)."""
        for f in self.folder.glob(f"{prefix}*.jpg"):
            f.unlink(missing_ok=True)

    def delete_sheet(self, sheet_id: str) -> None:
        for f in self.folder.glob(f"{sheet_id}-*.jpg"):
            f.unlink(missing_ok=True)


def page_jpeg(gray) -> bytes:
    """A scanned page, shrunk to PAGE_WIDTH, as JPEG bytes."""
    h, w = gray.shape[:2]
    if w > PAGE_WIDTH:
        gray = cv2.resize(gray, (PAGE_WIDTH, round(h * PAGE_WIDTH / w)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", gray, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
