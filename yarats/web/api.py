"""JSON API used by desk.js: one sheet, set an answer, accept, uploads in progress.
Every call needs a signed-in user on the sheet's course; POSTs need the CSRF header."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .auth import csrf_protect, require_user, role_in
from .context import ctx

router = APIRouter(prefix="/api", dependencies=[Depends(csrf_protect)])


class AnswerIn(BaseModel):
    position: int
    value: str          # "A".."E" or "blank"


@router.get("/sheet/{sid}")
def sheet(request: Request, sid: str):
    view, sid = ctx(request).sheet_for(request, sid)
    return view.sheets.state(sid)


@router.post("/sheet/{sid}/answer")
def answer(request: Request, sid: str, body: AnswerIn):
    c = ctx(request)
    view, sid = c.sheet_for(request, sid)
    c.not_closed(view)
    sheet = view.sheets[sid]
    if not 1 <= body.position <= len(sheet.questions):
        raise HTTPException(422, "No such question on this sheet")
    allowed = set(sheet.letters(body.position)) | {"blank"}
    if body.value not in allowed:
        raise HTTPException(422, f"Answer must be one of {sorted(allowed)}")
    user = require_user(request)
    c.store.set_answer(sid, body.position, body.value, "ta" if c.store.latest_scan(sid) else "manual",
                       user["id"])
    hold = c.store.holds().get(sid)
    if hold and hold["user_id"] == user["id"]:
        c.store.hold(sid, user["id"])                   # still working on it: ten more minutes
    return view.sheets.state(sid)


@router.post("/sheet/{sid}/accept")
def accept(request: Request, sid: str):
    c = ctx(request)
    view, sid = c.sheet_for(request, sid)
    c.not_closed(view)
    pending = view.sheets.state(sid)["pending"]
    if pending:
        qs = ", ".join(map(str, pending))
        return {"ok": False, "error": "rows still open", "pending": pending,
                "hint": f"Choose an answer for question{'s' if len(pending) > 1 else ''} {qs} first."}
    c.store.accept(sid, require_user(request)["id"])
    return view.sheets.state(sid)


@router.get("/uploads")
def uploads(request: Request, ids: str = ""):
    """The user's uploads (those in `ids`, comma-separated) and how far they are
    read, with the RATs their sheets belong to."""
    c = ctx(request)
    user = require_user(request)
    wanted = {int(i) for i in ids.split(",") if i.strip().isdecimal()}
    out = []
    for u in c.store.uploads():
        if (wanted and u["id"] not in wanted) or not role_in(c.store, user, u["course_id"]):
            continue
        row = {"id": u["id"], "filename": u["filename"], "pages": u["pages"], "done": u["done"],
               "state": u["state"], "error": u["error"], "rats": [], "set_aside": 0}
        if u["state"] == "done":
            s = c.uploads.summary(u)
            row.update(rats=[r["id"] for r in s["rats"]], set_aside=s["set_aside"])
        out.append(row)
    return out
