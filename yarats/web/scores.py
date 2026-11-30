"""A course's scores: every RAT with sheets, every student, in one table and one CSV.

    GET /courses/<id>/scores       the table (course staff)
    GET /courses/<id>/scores.csv   the same as CSV, for Canvas: one row per student, one
                                   column per RAT (points, out of the maximum in its header)

A score is there once the student's sheet is finished (read, reviewed and accepted, or
marked by hand); otherwise the cell is empty. Downloading the CSV notes the time on
every RAT in it, so a scoring change afterwards can say the download is out of date.
The exact columns for Canvas are to be settled (docs/canvas.md).
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from ..ratmd import split_title
from .auth import csrf_protect
from .context import Context, ctx
from .db import now
from .status import Status

router = APIRouter(dependencies=[Depends(csrf_protect)])


def course_scores(c: Context, course_id: str) -> dict:
    """{"rats": [{id, title, max, finished, sheets, stale}], "students": [{id, name, login,
    team, cells: [points or None, ...]}], "any": bool, "stale": [titles]}."""
    views = [v for v in c.rats.all(course_id) if v.state in ("printed", "closed")]
    views.sort(key=lambda v: (c.store.rat(v.id)["number"] or split_title(v.rat.title)[0] or 0, v.rat.title))
    rats, by_student = [], {}
    for i, v in enumerate(views):
        states = v.sheets.states()
        row = c.store.rat(v.id)
        changed, exported = row["scores_changed"], row["exported"]
        rats.append({"id": v.id, "title": v.rat.title, "max": states[0]["max_points"] if states else 0,
                     "finished": sum(s["status"] == Status.DONE.value for s in states), "sheets": len(states),
                     "stale": bool(changed and exported and exported <= changed)})
        for s in states:
            st = s["student"]
            entry = by_student.setdefault(st["id"], {"id": st["id"], "name": st["name"],
                                                     "login": st["student_no"], "team": st["team"],
                                                     "cells": [None] * len(views)})
            entry["cells"][i] = s["points"] if s["status"] == Status.DONE.value else None
    students = sorted(by_student.values(), key=lambda s: (s["name"].split()[-1].lower() if s["name"] else "",
                                                          s["name"]))
    return {"rats": rats, "students": students, "any": any(r["finished"] for r in rats),
            "stale": [r["title"] for r in rats if r["stale"]]}


@router.get("/courses/{course_id}/scores", response_class=HTMLResponse)
def scores_page(request: Request, course_id: str):
    c = ctx(request)
    course, _user = c.course(request, course_id)
    return c.templates.TemplateResponse(request, "scores.html", {"course": course,
                                                                 **course_scores(c, course_id)})


@router.get("/courses/{course_id}/scores.csv")
def scores_csv(request: Request, course_id: str):
    c = ctx(request)
    course, _user = c.course(request, course_id)
    table = course_scores(c, course_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["student_id", "name", "login", "team"]
               + [f"{r['title']} (of {r['max']})" for r in table["rats"]])
    for s in table["students"]:
        w.writerow([s["id"], s["name"], s["login"], s["team"] or ""]
                   + ["" if p is None else p for p in s["cells"]])
    for r in table["rats"]:
        c.store.update_rat(r["id"], exported=now())
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{course_id}_scores.csv"'})
