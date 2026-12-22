"""Uploaded PDFs of scanned sheets, read in the background, one page at a time.

An upload is saved as data/uploads/<id>.pdf and read by one worker thread, so the
page shows progress while it runs and a closed tab doesn't stop it. After a restart,
uploads still marked "reading" carry on from the page they had reached.

One worker serves every course, so none may keep it for long: when others wait, an
upload is read TURN pages at a time and then goes to the back of the queue; an upload
has at most MAX_PAGES pages, and a course at most MAX_WAITING pages still to be read.

Per page (outcomes from yarats.scan.pdf):
    sheet       stored as a scan, under its RAT (an upload can hold several). A
                clean or blank sheet is finished at once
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

from ..scan import ScanError, read_image
from ..scan.pdf import SHEET, PageRead, page_count, read_pdf, render_pages
from .limits import disk_full
from .media import Media, page_jpeg
from .store import Store

log = logging.getLogger("yarats.uploads")
MAX_PDF = 300 * 1024 * 1024
MAX_PAGES = 3000             # in one PDF (300 students, two-sided: 600 or so)
MAX_WAITING = 6000           # pages of one course not read yet
TURN = 50                    # pages read before another upload gets its turn


class UploadError(ValueError):
    pass


class Uploads:
    def __init__(self, rats, store: Store, media: Media, folder: Path):
        self.rats, self.store, self.media = rats, store, media          # rats: rats.Rats
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._queue: queue.Queue[int] = queue.Queue()
        self._worker = threading.Thread(target=self._run, name="yarats-uploads", daemon=True)
        self._worker.start()
        for u in store.uploads():
            if u["state"] == "reading":
                self._queue.put(u["id"])

    # ---- adding ------------------------------------------------------------
    def add(self, course_id: str, filename: str, data: bytes, user: int | None = None) -> int:
        """Store a PDF and queue it for reading; returns the upload id. UploadError says why not."""
        if not data.startswith(b"%PDF"):
            raise UploadError(f"{filename} is not a PDF")
        try:
            pages = page_count(data)
        except Exception as e:                      # pypdfium2 raises its own error type
            raise UploadError(f"{filename} could not be opened as a PDF ({e})") from e
        if not pages:
            raise UploadError(f"{filename} has no pages")
        if pages > MAX_PAGES:
            raise UploadError(f"{filename} has {pages} pages: at most {MAX_PAGES} in one PDF")
        waiting = sum(u["pages"] - u["done"] for u in self.store.uploads([course_id])
                      if u["state"] == "reading")
        if waiting + pages > MAX_WAITING:
            raise UploadError(f"{filename} has to wait: {waiting} pages of this course are still being read")
        if full := disk_full(self.folder):
            raise UploadError(full)
        uid = self.store.new_upload(course_id, filename, pages, user)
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

    def summary(self, upload) -> dict:
        """What a read upload held: sheets per RAT (title, count), back sides, pages that
        couldn't be read, and pages set aside (sheets of another course or a closed RAT,
        or a QR code that isn't one of this course's sheets)."""
        pages = self.store.pages(upload_id=upload["id"])
        per_rat: dict[str, int] = {}
        for p in pages:
            if p["outcome"] in ("sheet", "duplicate") and p["rat_id"]:
                per_rat[p["rat_id"]] = per_rat.get(p["rat_id"], 0) + 1
        rats = [{"id": rid, "title": (row["title"] if (row := self.store.rat(rid)) else rid), "sheets": n}
                for rid, n in sorted(per_rat.items(), key=lambda kv: -kv[1])]
        count = {o: sum(p["outcome"] == o for p in pages)
                 for o in ("no_sheet", "unreadable", "unknown", "duplicate")}
        closed = sum(p["outcome"] == "unknown" and "which is closed" in (p["message"] or "") for p in pages)
        return {"rats": rats, "sheets": sum(per_rat.values()), "backs": count["no_sheet"],
                "unreadable": count["unreadable"], "set_aside": count["unknown"], "closed": closed,
                "duplicates": count["duplicate"]}

    # ---- reading -----------------------------------------------------------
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
        course = u["course_id"]
        for p in read_pdf(self.pdf(uid), lambda sid: self.rats.lookup(sid, course), start=u["done"]):
            self.take(uid, p, u["user_id"])
            self.store.upload_progress(uid, p.page)
            if p.page % TURN == 0 and p.page < u["pages"] and not self._queue.empty():
                self._queue.put(uid)                  # the others' turn; then on from here
                return
        rats = self.store.upload_rats(uid)
        if rats:                                  # back sides and unreadable pages: the upload's main RAT
            self.store.set_upload_pages_rat(uid, rats[0])
        self.store.upload_progress(uid, u["pages"], "done")

    def take(self, uid: int, p: PageRead, user: int | None = None) -> None:
        if p.outcome == SHEET:
            self._sheet(uid, p, user=user)
            return
        message = p.message
        view = self.rats.of_sheet(p.sheet_id) if p.outcome == "unknown" else None
        if view and view.course_id == self.store.upload(uid)["course_id"]:
            message = f"a sheet of {view.rat.title}, which is closed"
        elif p.outcome == "unknown":
            message = "not a sheet of this course"
        prefix = self.media.save_page(uid, p.page, p.image)
        self.store.add_page(uid, p.page, p.outcome, p.sheet_id, p.markers, message, prefix)

    def _sheet(self, uid: int, p: PageRead, page_id: int | None = None, user: int | None = None) -> None:
        read, sid = p.read, p.sheet_id
        view = self.rats.of_sheet(sid)
        rows = [(r.position, r.states, "blank" if read.blank else r.result, "" if read.blank else r.reason)
                for r in read.rows]
        old = self.store.answers(sid)
        finals = None
        if old:
            if all(old.get(pos) is not None and old[pos]["auto"] == auto for pos, _, auto, _ in rows):
                if page_id is None:
                    prefix = self.media.save_page(uid, p.page, p.image)
                    self.store.add_page(uid, p.page, "duplicate", sid, p.markers,
                                        "read the same as before", prefix, view.id)
                else:
                    self.store.set_page(page_id, assigned=sid, message="read the same as before")
                return
            rows, finals = _merge(rows, old)
        pending = any((finals or {}).get(pos, None if auto == "review" else auto) is None
                      for pos, _, auto, _ in rows)
        if page_id is None:
            page_id = self.store.add_page(uid, p.page, SHEET, sid, p.markers, rat_id=view.id)
        prefix = self.media.save_scan(page_jpeg(p.image), read, view.sheets.option_counts(sid))
        self.store.set_page(page_id, image=prefix, rat_id=view.id)
        self.store.save_scan(sid, prefix, p.markers, rows, page_id=page_id, blank=read.blank,
                             confirmed=not pending, finals=finals, user=user)

    # ---- a page nobody could identify --------------------------------------
    def assign(self, page_id: int, sid: str, user: int | None = None) -> bool:
        """A TA says whose sheet an unreadable page is. Read again with that sheet id;
        True if it could be read, False if it stays for entering by hand."""
        pg = self.store.page(page_id)
        view = self.rats.of_sheet(sid)
        self.store.set_page(page_id, assigned=sid, rat_id=view.id)
        pdf = self.pdf(pg["upload_id"])
        if not pdf.exists():
            return False
        gray = next(render_pages(pdf, start=pg["page"] - 1))
        try:
            read = read_image(gray, lambda _sid: view.sheets.option_counts(sid), sid, view.layout)
        except ScanError:
            return False
        self._sheet(pg["upload_id"], PageRead(pg["page"], SHEET, sid, read, read.markers_found, image=gray),
                    page_id=page_id, user=user)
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
