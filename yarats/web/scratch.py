"""The scratchcard: what a team's phone opens (docs/website.md, The tRAT). No account: the
team's link (its QR code) or short code is the credential, and the card only shows
while the tRAT is open.

    GET  /t                      type the code printed under the QR code
    POST /t                      -> /t/<code>
    GET  /t/<link or code>       the scratchcard (scratch.html with scratch.js)
    GET  /t/<...>/card?v=<v>     the card as JSON; the phone asks every few seconds,
                                 sending the version (`v`) of the card it has: if
                                 nothing changed, {"v", "same": true, "left"?} only
    POST /t/<...>/scratch        JSON {question, letter, seen} -> {result, card}; a right
                                 scratch may finish the last team's card, which closes a
                                 tRAT set to close when every team is done

Every card carries its version (`v`, Trat.version). Most polls find nothing new; those
are answered from the RAT's row and three counts, without parsing the RAT or building
the card, which is most of a poll's work (docs/deploy.md, Load tests).

No session and no CSRF token here: the link is the credential, and a scratch must be
sent as JSON, which a form on another site can't do. Each phone gets a random id in a
cookie (DEVICE), stored with its scratches. Wrong links and codes are throttled per
address (LOOKUPS); a right one always works, since a class shares one address and a
student with made-up codes must not stop the other teams. (Guessing gains nothing by
that: a code is one of 32^8, a link far more.)
"""
from __future__ import annotations

import secrets
from dataclasses import replace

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


def _team(request: Request, credential: str):
    """(team sheet, RAT row) for a link or code, or None (the miss is counted). A tRAT
    whose time is up is closed here (Trat.expire_row)."""
    c = ctx(request)
    row = c.trat.lookup(credential)
    rat = c.store.rat(row["rat_id"]) if row else None
    if rat is None:
        if LOOKUPS.blocked(_address(request)):
            raise HTTPException(429, "Too many wrong codes from here. Wait a few minutes.")
        LOOKUPS.fail(_address(request))
        return None
    if c.trat.expire_row(rat):                       # its time is up: closed now
        rat = c.store.rat(rat["id"])
    return row, rat


def _find(request: Request, credential: str):
    """(team sheet, RAT view) for a link or code, or None (the miss is counted)."""
    found = _team(request, credential)
    if found is None:
        return None
    row, rat = found
    view = ctx(request).rats.get(rat["id"], with_key=False)
    return (row, view) if view else None


def _public(c: Context, view, row) -> dict:
    """The card as the phone sees it, with its version (read first: never newer than the card)."""
    v = c.trat.version(view.row, row)
    return {**c.trat.public(view, c.trat.card(view, row)), "v": v}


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
    response = _page(c, "scratch.html", card=_public(c, view, row), poll=POLL_SECONDS)
    if not request.cookies.get(DEVICE):
        response.set_cookie(DEVICE, secrets.token_urlsafe(12), max_age=7 * 24 * 3600, httponly=True,
                            samesite="lax", path="/t")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/t/{credential}/card")
def card_json(request: Request, credential: str, v: str = ""):
    """The card, or with `v` the version the phone has: "same" if nothing changed."""
    c = ctx(request)
    found = _team(request, credential)
    if found is None:
        raise HTTPException(404, "No such team sheet")
    row, rat = found
    headers = {"Cache-Control": "no-store"}
    if v:
        now = c.trat.version(rat, row)
        if now == v:
            return JSONResponse({"v": now, "same": True, **c.trat.left(rat)}, headers=headers)
    return JSONResponse(_public(c, c.rats.get(rat["id"], with_key=False), row), headers=headers)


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
    if result == "right":                                        # the last team done?
        c.trat.close_if_all_done(view)
    view = replace(view, row=c.store.rat(view.id) or view.row)   # closed meanwhile?
    return {"result": result, "card": _public(c, view, row)}
