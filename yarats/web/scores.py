"""A course's scores: every RAT with sheets, every student, in one table and one CSV.

    GET /courses/<id>/scores       the table (course staff)
    GET /courses/<id>/scores.csv   the same as CSV, for Canvas: one row per student, a
                                   column per RAT ("iRAT 3 (of 10)") and its tRAT ("tRAT 3"),
                                   only those ready (results.py): the table greys out the rest
    POST /rats/<id>/in-scores      leave a RAT out of the download by hand, or take it back in
                                   (course admins)

A score is there once the student's sheet is finished (read, reviewed and accepted, or
marked by hand); otherwise the cell is empty. Downloading the CSV notes the time on
every RAT in it, so a scoring change afterwards can say the download is out of date.
The exact columns for Canvas are to be settled (docs/canvas.md).
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, Response

from .auth import csrf_protect, require_user, role_in
from .context import ctx
from .db import now
from .results import course_scores
from .views import back

router = APIRouter(dependencies=[Depends(csrf_protect)])


@router.get("/courses/{course_id}/scores", response_class=HTMLResponse)
def scores_page(request: Request, course_id: str):
    c = ctx(request)
    course, user = c.course(request, course_id)
    return c.templates.TemplateResponse(request, "scores.html", {
        "course": course, "role": role_in(c.store, user, course_id), **course_scores(c, course_id)})


@router.get("/courses/{course_id}/scores.csv")
def scores_csv(request: Request, course_id: str):
    c = ctx(request)
    course, _user = c.course(request, course_id)
    table = course_scores(c, course_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    keep = [i for i, col in enumerate(table["columns"]) if col["included"]]
    w.writerow(["student_id", "name", "login", "team"]
               + [f"{table['columns'][i]['label']} (of {table['columns'][i]['max']})" for i in keep])
    for s in table["students"]:
        w.writerow([s["id"], s["name"], s["login"], s["team"] or ""]
                   + ["" if s["cells"][i] is None else s["cells"][i] for i in keep])
    for rid in {table["columns"][i]["rat"] for i in keep}:
        c.store.update_rat(rid, exported=now())
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{course_id}_scores.csv"'})


@router.post("/rats/{rat_id}/in-scores")
def in_scores(request: Request, rat_id: str, include: int = Form(...)):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    c.store.set_in_scores(view.id, bool(include), require_user(request)["id"])
    return back(f"/courses/{view.course_id}/scores")
