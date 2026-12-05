"""The scratchcard: what a team's phone opens (docs/trat-plan.md). No account: the
team's link (its QR code) or short code is the credential, and the card only shows
while the tRAT is open.

    GET  /t                      type the code printed under the QR code
    POST /t                      -> /t/<code>
    GET  /t/<link or code>       the scratchcard (scratch.html with scratch.js)
    GET  /t/<...>/card           the card as JSON; the phone asks every few seconds
    POST /t/<...>/scratch        JSON {question, letter, seen} -> {result, card}

No session and no CSRF token here: the link is the credential, and a scratch must be
sent as JSON, which a form on another site can't do. Each phone gets a random id in a
cookie (DEVICE), stored with its scratches. Wrong links and codes are throttled per
address (LOOKUPS).
"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from ..sheet_ids import normalise
from .auth import Throttle
from .context import Context, ctx

router = APIRouter()

DEVICE = "yarats_device"
LOOKUPS = Throttle(30, 10 * 60)              # wrong links or codes per address, in 10 minutes
POLL_SECONDS = 3


class ScratchIn(BaseModel):
    question: int
    letter: str
    seen: int


def _page(c: Context, name: str, status: int = 200, **values) -> HTMLResponse:
    """Rendered without the staff pages' context (no session, no CSRF token)."""
    return HTMLResponse(c.templates.env.get_template(name).render(**values), status_code=status)


def _address(request: Request) -> str:
    return request.client.host if request.client else "?"


def _find(request: Request, credential: str):
    """(team sheet, RAT view) for a link or code, or None (the miss is counted)."""
    c = ctx(request)
    if LOOKUPS.blocked(_address(request)):
        raise HTTPException(429, "Too many wrong codes from here. Wait a few minutes.")
    row = c.trat.lookup(credential)
    view = c.rats.get(row["rat_id"], with_key=False) if row else None
    if view is None:
        LOOKUPS.fail(_address(request))
        return None
    if c.trat.expire(view):                          # its time is up: closed now
        view = c.rats.get(view.id, with_key=False)
    return row, view


@router.get("/t", response_class=HTMLResponse)
def code_page(request: Request):
    return _page(ctx(request), "scratch_code.html", code="", error="")


@router.post("/t", response_class=HTMLResponse)
def code_entered(request: Request, code: str = Form("")):
    c = ctx(request)
    found = _find(request, code) if code.strip() else None
    if found is None:
        return _page(c, "scratch_code.html", 404, code=code,
                     error="No team sheet has this code. Check it against the sheet and try again.")
    return RedirectResponse(f"/t/{normalise(code)}", status_code=303)


@router.get("/t/{credential}", response_class=HTMLResponse)
def card_page(request: Request, credential: str):
    c = ctx(request)
    found = _find(request, credential)
    if found is None:
        return _page(c, "scratch_code.html", 404, code="",
                     error="This link doesn't open a team sheet. Scan the QR code again, or type the code.")
    row, view = found
    card = c.trat.public(view, c.trat.card(view, row))
    response = _page(c, "scratch.html", card=card, poll=POLL_SECONDS)
    if not request.cookies.get(DEVICE):
        response.set_cookie(DEVICE, secrets.token_urlsafe(12), max_age=7 * 24 * 3600, httponly=True,
                            samesite="lax", path="/t")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/t/{credential}/card")
def card_json(request: Request, credential: str):
    c = ctx(request)
    found = _find(request, credential)
    if found is None:
        raise HTTPException(404, "No such team sheet")
    row, view = found
    return JSONResponse(c.trat.public(view, c.trat.card(view, row)), headers={"Cache-Control": "no-store"})


@router.post("/t/{credential}/scratch")
def scratch(request: Request, credential: str, body: ScratchIn):
    """Scratch one letter. `seen`: how many scratches the phone knew of on that question.
    The answer says what happened ("right", "wrong", or why nothing was scratched:
    "stale", "repeat", "found", "closed") and carries the card as it is now."""
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415, "Send the scratch as JSON")
    c = ctx(request)
    found = _find(request, credential)
    if found is None:
        raise HTTPException(404, "No such team sheet")
    row, view = found
    result = c.trat.scratch(view, row, body.question, body.letter.strip().upper(), body.seen,
                            device=request.cookies.get(DEVICE))
    if result == "invalid":
        raise HTTPException(422, "No such question or letter on this card")
    view = c.rats.get(view.id, with_key=False)      # the tRAT may have been closed meanwhile
    return {"result": result, "card": c.trat.public(view, c.trat.card(view, row))}
