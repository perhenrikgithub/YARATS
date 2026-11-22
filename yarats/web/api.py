"""JSON API used by desk.js: one sheet, set an answer, accept, uploads in progress."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .context import ctx

router = APIRouter(prefix="/api")


class AnswerIn(BaseModel):
    position: int
    value: str          # "A".."E" or "blank"


@router.get("/sheet/{sid}")
def sheet(request: Request, sid: str):
    view, sid = ctx(request).sheet(sid)
    return view.sheets.state(sid)


@router.post("/sheet/{sid}/answer")
def answer(request: Request, sid: str, body: AnswerIn):
    c = ctx(request)
    view, sid = c.sheet(sid)
    sheet = view.sheets[sid]
    if not 1 <= body.position <= len(sheet.questions):
        raise HTTPException(422, "No such question on this sheet")
    allowed = set(sheet.letters(body.position)) | {"blank"}
    if body.value not in allowed:
        raise HTTPException(422, f"Answer must be one of {sorted(allowed)}")
    c.store.set_answer(sid, body.position, body.value, "ta" if c.store.latest_scan(sid) else "manual")
    return view.sheets.state(sid)


@router.post("/sheet/{sid}/accept")
def accept(request: Request, sid: str):
    c = ctx(request)
    view, sid = c.sheet(sid)
    pending = view.sheets.state(sid)["pending"]
    if pending:
        qs = ", ".join(map(str, pending))
        return {"ok": False, "error": "rows still open", "pending": pending,
                "hint": f"Choose an answer for question{'s' if len(pending) > 1 else ''} {qs} first."}
    c.store.accept(sid)
    return view.sheets.state(sid)


@router.get("/uploads")
def uploads(request: Request, ids: str = ""):
    """Uploads and how far they are read (all, or those in `ids`, comma-separated),
    with the RATs their sheets belong to."""
    c = ctx(request)
    wanted = {int(i) for i in ids.split(",") if i.strip().isdigit()}
    return [{"id": u["id"], "filename": u["filename"], "pages": u["pages"], "done": u["done"],
             "state": u["state"], "error": u["error"], "rats": c.store.upload_rats(u["id"])}
            for u in c.store.uploads() if not wanted or u["id"] in wanted]
