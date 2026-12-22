"""The tRAT for the course's staff (docs/website.md, The tRAT). The team sheets are built with
the students' sheets, in the same PDF (builds.py).

    POST /rats/<id>/trat/open       teams may scratch (TAs); its clock starts
    POST /rats/<id>/trat/timer      a time limit in minutes (empty: none), whether the tRAT
                                    closes by itself when it is reached, and whether it
                                    closes by itself once every team is done
    POST /rats/<id>/trat/message    a line for every team's phone ("5 minutes left"), shown
                                    until replaced; empty clears it
    POST /rats/<id>/trat/close      no more scratches; the scores count
    POST /rats/<id>/trat/cancel     the tRAT won't count: each student's iRAT score counts
                                    for it too (opening it again undoes this); not once it
                                    is closed (completed)
    GET  /rats/<id>/trat            the live view: every team's card (marked once the team
                                    is done, with how many are), and each student's tRAT score
    GET  /rats/<id>/trat/cards      the cards alone, for the live view to fetch every few seconds
    POST /rats/<id>/trat/void       a mis-tap: the scratch no longer counts (with why)
    POST /rats/<id>/trat/score      one student's tRAT score by hand (with why), or back
                                    to the team's score; neither once the RAT is closed
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from .auth import csrf_protect, require_user, role_in
from .context import Context, ctx
from .rats import RatView
from .trat import MESSAGE_LENGTH, clean_message
from .views import back, page

router = APIRouter(dependencies=[Depends(csrf_protect)])


MAX_MINUTES = 180


def _live(c: Context, view: RatView) -> dict:
    states = view.sheets.states()
    cards = c.trat.cards(view)
    scores = c.trat.student_scores(view, states, cards)
    students = sorted(states, key=lambda st: (st["student"]["team"] or "", st["student"]["name"]))
    return {"cards": cards, "scores": scores, "students": students, "hand": c.store.trat_scores(view.id),
            "max": c.trat.max_points(view), "scratching": sum(bool(k.scratches) for k in cards),
            "done": sum(k.done for k in cards), "timer": c.trat.timer(view)}


def _view(c: Context, request: Request, rat_id: str) -> RatView:
    """The RAT, its tRAT closed first if it closes by itself and its time is up or every
    team is done."""
    view = c.rat_for(request, rat_id)
    return c.rats.get(view.id) if c.trat.expire(view) or c.trat.close_if_all_done(view) else view


@router.post("/rats/{rat_id}/trat/open")
def open_trat(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with printed sheets, not closed, can have its tRAT opened")
    if not c.store.team_sheets(view.id):
        raise HTTPException(409, "This RAT has no team sheets")
    c.store.set_trat_state(view.id, "open", require_user(request)["id"])
    return back(f"/rats/{view.id}/trat")


@router.post("/rats/{rat_id}/trat/timer")
def trat_timer(request: Request, rat_id: str, minutes: str = Form(""), autoclose: str = Form(""),
               whendone: str = Form("")):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state != "printed" or not c.store.team_sheets(view.id):
        raise HTTPException(409, "This RAT has no tRAT to time")
    minutes = minutes.strip()
    if minutes and not (minutes.isdecimal() and 1 <= int(minutes) <= MAX_MINUTES):
        raise HTTPException(422, f"The time limit must be a whole number of minutes from 1 to {MAX_MINUTES}, "
                                 "or empty")
    c.store.set_trat_timer(view.id, int(minutes) if minutes else None, bool(minutes and autoclose),
                           bool(whendone), require_user(request)["id"])
    return back(f"/rats/{view.id}/trat")


@router.post("/rats/{rat_id}/trat/message")
def trat_message(request: Request, rat_id: str, text: str = Form("")):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state != "printed" or not c.store.team_sheets(view.id):
        raise HTTPException(409, "This RAT has no tRAT to send a message to")
    text = clean_message(text)
    if len(text) > MESSAGE_LENGTH:
        raise HTTPException(422, f"Keep the message to {MESSAGE_LENGTH} characters: it is one line on a "
                                 "phone")
    c.store.set_trat_message(view.id, text or None, require_user(request)["id"])
    return back(f"/rats/{view.id}/trat")


@router.post("/rats/{rat_id}/trat/close")
def close_trat(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.row["trat_state"] != "open":
        raise HTTPException(409, "The tRAT isn't open")
    c.store.set_trat_state(view.id, "closed", require_user(request)["id"])
    return back(f"/rats/{view.id}/trat")


@router.post("/rats/{rat_id}/trat/cancel")
def cancel_trat(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if not c.store.team_sheets(view.id) or view.row["trat_state"] == "cancelled" or view.state != "printed":
        raise HTTPException(409, "There is no tRAT to cancel")
    if view.row["trat_state"] == "closed":
        raise HTTPException(409, "The tRAT is completed, so it can't be cancelled: leave the RAT out of the "
                                 "scores instead")
    c.store.set_trat_state(view.id, "cancelled", require_user(request)["id"])
    return back(f"/rats/{view.id}#trat")


@router.get("/rats/{rat_id}/trat", response_class=HTMLResponse)
def live_view(request: Request, rat_id: str):
    c = ctx(request)
    view = _view(c, request, rat_id)
    if view.state == "draft":
        return back(f"/rats/{view.id}")
    return page(request, c, "trat.html", view=view, rat=view.rat, course=c.store.course(view.course_id),
                state=view.row["trat_state"], role=role_in(c.store, require_user(request), view.course_id),
                message_length=MESSAGE_LENGTH,
                **_live(c, view))


@router.get("/rats/{rat_id}/trat/cards", response_class=HTMLResponse)
def live_cards(request: Request, rat_id: str):
    c = ctx(request)
    view = _view(c, request, rat_id)
    return page(request, c, "_tratcards.html", view=view, state=view.row["trat_state"], **_live(c, view))


@router.post("/rats/{rat_id}/trat/void")
def void_scratch(request: Request, rat_id: str, scratch: int = Form(...), reason: str = Form("")):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    c.not_closed(view)
    s = next(iter(c.store.scratches_by_id([scratch])), None)
    if s is None or s["rat_id"] != view.id:
        raise HTTPException(404, "Not found")
    if not reason.strip():
        raise HTTPException(422, "Say why the scratch is voided")
    c.store.void_scratch(scratch, reason.strip(), require_user(request)["id"])
    return back(f"/rats/{view.id}/trat#team-{s['team']}")


@router.post("/rats/{rat_id}/trat/score")
def set_score(request: Request, rat_id: str, student_id: str = Form(...), points: str = Form(""),
              reason: str = Form("")):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    c.not_closed(view)
    if student_id not in {s.student.id for s in view.key.sheets}:
        raise HTTPException(404, "Not found")
    top = c.trat.max_points(view)
    user = require_user(request)["id"]
    if not points.strip():
        c.store.set_trat_score(view.id, student_id, None, user=user)
    elif points.strip().isdecimal() and 0 <= int(points) <= top:
        if not reason.strip():
            raise HTTPException(422, "Say why the score is set by hand")
        c.store.set_trat_score(view.id, student_id, int(points), reason.strip(), user)
    else:
        raise HTTPException(422, f"The score must be a whole number from 0 to {top}")
    return back(f"/rats/{view.id}/trat#students")
