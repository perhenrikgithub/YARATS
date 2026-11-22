"""Uploaded PDFs of scanned sheets, read in the background, one page at a time.

An upload is saved as data/uploads/<id>.pdf and read by one worker thread, so the
page shows progress while it runs and a closed tab doesn't stop it. After a restart,
uploads still marked "reading" carry on from the page they had reached.

Per page (outcomes from yarats.scan.pdf):
    sheet       stored as a scan. A clean or blank sheet is finished at once
                (confirmed); a sheet with flagged rows waits for a TA to accept it.
    duplicate   a sheet read before, read the same again: nothing changes.
                If it reads differently, the new scan is stored: rows that agree
                keep their current answer (also one a TA chose), rows that differ
                go to the TA with the reason "rescan".
    no_sheet, unreadable, unknown
                the page image is kept for the TA. An unreadable page can be
                assigned to a student (assign()), which reads it again with that
                sheet id, or leaves it beside the sheet for entering by hand.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path

from ..scan import ScanError, read_photo
from ..scan.pdf import SHEET, PageRead, page_count, read_pdf, render_pages
from .media import Media, page_jpeg
from .sheets import Sheets
from .store import Store

log = logging.getLogger("yarats.uploads")
MAX_PDF = 300 * 1024 * 1024


class UploadError(ValueError):
    pass


class Uploads:
    def __init__(self, sheets: Sheets, store: Store, media: Media, folder: Path, layout: str | None):
        self.sheets, self.store, self.media, self.layout = sheets, store, media, layout
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._queue: queue.Queue[int] = queue.Queue()
        self._worker = threading.Thread(target=self._run, name="yarats-uploads", daemon=True)
        self._worker.start()
        for u in store.uploads():
            if u["state"] == "reading":
                self._queue.put(u["id"])

    # ---- adding ------------------------------------------------------------
    def add(self, filename: str, data: bytes) -> int:
        """Store a PDF and queue it for reading; returns the upload id."""
        if not data.startswith(b"%PDF"):
            raise UploadError(f"{filename} is not a PDF")
        try:
            pages = page_count(data)
        except Exception as e:                      # pypdfium2 raises its own error type
            raise UploadError(f"{filename} could not be opened as a PDF ({e})") from e
        if not pages:
            raise UploadError(f"{filename} has no pages")
        uid = self.store.new_upload(filename, pages)
        self.pdf(uid).write_bytes(data)
        self._queue.put(uid)
        return uid

    def pdf(self, upload_id: int) -> Path:
        return self.folder / f"{upload_id}.pdf"

    def wait(self, upload_id: int, timeout: float = 60) -> str:
        """Block until an upload is read (for tests and scripts); returns its state."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            state = self.store.upload(upload_id)["state"]
            if state != "reading":
                return state
            time.sleep(0.05)
        raise TimeoutError(f"upload {upload_id} still reading after {timeout} s")

    # ---- reading -----------------------------------------------------------
    def _lookup(self, sid: str):
        counts = self.sheets.option_counts(sid)
        return None if counts is None else (counts, self.layout)

    def _run(self) -> None:
        while True:
            uid = self._queue.get()
            try:
                self._read(uid)
            except Exception as e:                  # keep the worker alive for the next upload
                log.exception("upload %s failed", uid)
                u = self.store.upload(uid)
                self.store.upload_progress(uid, u["done"] if u else 0, "failed", str(e))

    def _read(self, uid: int) -> None:
        u = self.store.upload(uid)
        for p in read_pdf(self.pdf(uid), self._lookup, start=u["done"]):
            self.take(uid, p)
            self.store.upload_progress(uid, p.page)
        self.store.upload_progress(uid, u["pages"], "done")

    def take(self, uid: int, p: PageRead) -> None:
        if p.outcome == SHEET:
            self._sheet(uid, p)
        else:
            prefix = self.media.save_page(uid, p.page, p.image)
            self.store.add_page(uid, p.page, p.outcome, p.sheet_id, p.markers, p.message, prefix)

    def _sheet(self, uid: int, p: PageRead, page_id: int | None = None) -> None:
        read, sid = p.read, p.sheet_id
        rows = [(r.position, r.states, "blank" if read.blank else r.result, "" if read.blank else r.reason)
                for r in read.rows]
        old = self.store.answers(sid)
        finals = None
        if old:
            if all(old.get(pos) is not None and old[pos]["auto"] == auto for pos, _, auto, _ in rows):
                if page_id is None:
                    prefix = self.media.save_page(uid, p.page, p.image)
                    self.store.add_page(uid, p.page, "duplicate", sid, p.markers,
                                        "read the same as before", prefix)
                else:
                    self.store.set_page(page_id, assigned=sid, message="read the same as before")
                return
            rows, finals = _merge(rows, old)
        pending = any((finals or {}).get(pos, None if auto == "review" else auto) is None
                      for pos, _, auto, _ in rows)
        if page_id is None:
            page_id = self.store.add_page(uid, p.page, SHEET, sid, p.markers)
        prefix = self.media.save_scan(page_jpeg(p.image), read, self.sheets.option_counts(sid))
        self.store.set_page(page_id, image=prefix)
        self.store.save_scan(sid, prefix, p.markers, rows, page_id=page_id, blank=read.blank,
                             confirmed=not pending, finals=finals)

    # ---- a page nobody could identify --------------------------------------
    def assign(self, page_id: int, sid: str) -> bool:
        """A TA says whose sheet an unreadable page is. Read again with that sheet id;
        True if it could be read, False if it stays for entering by hand."""
        pg = self.store.page(page_id)
        gray = next(render_pages(self.pdf(pg["upload_id"]), start=pg["page"] - 1))
        self.store.set_page(page_id, assigned=sid)
        try:
            read = read_photo(gray, lambda _sid: self.sheets.option_counts(sid), sid, self.layout)
        except ScanError:
            return False
        self._sheet(pg["upload_id"], PageRead(pg["page"], SHEET, sid, read, read.markers_found, image=gray),
                    page_id=page_id)
        return True


def _merge(rows: list[tuple], old: dict) -> tuple[list[tuple], dict[int, str | None]]:
    """A sheet read again, differently. Rows that read the same as before, or that
    now read as the answer that already counts, keep that answer; the others go to
    the TA."""
    merged, finals = [], {}
    for pos, states, auto, reason in rows:
        o = old.get(pos)
        if o is None:
            merged.append((pos, states, auto, reason))
        elif o["auto"] == auto or (o["final"] is not None and o["final"] == auto):
            merged.append((pos, states, auto, reason))
            finals[pos] = o["final"]
        else:                    # keep the reader's own reason when it has one (e.g. two marks now)
            merged.append((pos, states, "review", reason if auto == "review" else "rescan"))
            finals[pos] = None
    return merged, finals
