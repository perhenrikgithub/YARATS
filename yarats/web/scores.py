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

from .auth import csrf_protect
from .context import ctx
from .db import now
from .results import course_scores

router = APIRouter(dependencies=[Depends(csrf_protect)])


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
