"""JSON API used by app.js and desk.js: progress, one sheet, scan a photo, set an
answer, confirm (accept), retake (discard), uploads in progress."""
from __future__ import annotations

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..scan import ScanError, read_photo
from ..sheet_ids import is_valid, normalise
from .context import ctx

router = APIRouter(prefix="/api")
MAX_UPLOAD = 25 * 1024 * 1024


class AnswerIn(BaseModel):
    position: int
    value: str          # "A".."E" or "blank"


def _with_progress(c, sid: str, **extra) -> dict:
    states = c.sheets.states()
    state = next(s for s in states if s["sheet_id"] == sid)
    return {**state, **extra, "progress": c.sheets.progress(states)}


@router.get("/progress")
def progress(request: Request):
    c = ctx(request)
    return c.sheets.progress(c.sheets.states())


@router.get("/sheet/{sid}")
def sheet(request: Request, sid: str):
    c = ctx(request)
    return c.sheets.state(c.known(sid))


@router.post("/scan")
def scan(request: Request, photo: UploadFile = File(...), replace: bool = Form(False),
         sheet_id: str | None = Form(None)):
    c = ctx(request)
    raw = photo.file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        return {"ok": False, "error": "photo too large", "hint": "Photos up to 25 MB."}
    gray = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return {"ok": False, "error": "not an image",
                "hint": "The photo couldn't be opened. Try again with the camera."}
    if sheet_id:
        sheet_id = normalise(sheet_id)
        if not is_valid(sheet_id):
            return {"ok": False, "error": "invalid sheet id",
                    "hint": "That sheet ID isn't valid. Check the characters under the QR code.",
                    "ask_sheet_id": True}
    try:
        read = read_photo(gray, c.sheets.option_counts, sheet_id, c.layout)
    except ScanError as e:
        return {"ok": False, "error": str(e), "hint": e.hint, "ask_sheet_id": "QR" in str(e)}
    sid = read.sheet_id
    if c.store.has_answers(sid) and not replace:
        st = c.sheets.state(sid)
        return {"ok": False, "duplicate": True, "sheet_id": sid,
                "student": st["student"], "status": st["status"], "error": "already scanned",
                "hint": f"{st['student']['name']}'s sheet is already in. Replace it with this photo?"}
    prefix = c.media.save_scan(raw, read, c.sheets.option_counts(sid))
    c.store.save_scan(sid, prefix, read.markers_found,
                      [(r.position, r.states, r.result, r.reason) for r in read.rows])
    return _with_progress(c, sid, replaced=replace)


@router.post("/sheet/{sid}/answer")
def answer(request: Request, sid: str, body: AnswerIn):
    c = ctx(request)
    sid = c.known(sid)
    sheet = c.sheets[sid]
    if not 1 <= body.position <= len(sheet.questions):
        raise HTTPException(422, "No such question on this sheet")
    allowed = set(sheet.letters(body.position)) | {"blank"}
    if body.value not in allowed:
        raise HTTPException(422, f"Answer must be one of {sorted(allowed)}")
    c.store.set_answer(sid, body.position, body.value, "ta" if c.store.latest_scan(sid) else "manual")
    return c.sheets.state(sid)


@router.post("/sheet/{sid}/confirm")
def confirm(request: Request, sid: str):
    c = ctx(request)
    sid = c.known(sid)
    pending = c.sheets.state(sid)["pending"]
    if pending:
        qs = ", ".join(map(str, pending))
        return {"ok": False, "error": "rows still open", "pending": pending,
                "hint": f"Choose an answer for question{'s' if len(pending) > 1 else ''} {qs} first."}
    scan = c.store.latest_scan(sid)
    c.store.confirm(sid)
    if scan and not scan["page_id"]:          # a phone photo goes; a scanned page stays until the RAT closes
        c.sheets.drop_images(sid)
    return _with_progress(c, sid)


@router.post("/sheet/{sid}/discard")
def discard(request: Request, sid: str):
    """Retake photo: drop the scan that is waiting for confirmation, so the sheet
    is not scanned again. A confirmed sheet is replaced by scanning it instead."""
    c = ctx(request)
    sid = c.known(sid)
    scan = c.store.latest_scan(sid)
    if not scan or scan["confirmed"]:
        return {"ok": False, "error": "nothing to retake",
                "hint": "This sheet has no unconfirmed scan. Scan it again to replace it."}
    c.store.discard_scan(sid)
    c.sheets.drop_images(sid)
    return _with_progress(c, sid)


@router.get("/uploads")
def uploads(request: Request, ids: str = ""):
    """Uploads and how far they are read (all, or those in `ids`, comma-separated)."""
    c = ctx(request)
    wanted = {int(i) for i in ids.split(",") if i.strip().isdigit()}
    return [{"id": u["id"], "filename": u["filename"], "pages": u["pages"], "done": u["done"],
             "state": u["state"], "error": u["error"]}
            for u in c.store.uploads() if not wanted or u["id"] in wanted]
