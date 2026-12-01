"""A course's scores: every RAT with sheets, every student, in one table and one CSV.

    GET /courses/<id>/scores       the table (course staff)
    GET /courses/<id>/scores.csv   the same as CSV, for Canvas: one row per student, their
                                   total, then per RAT its iRAT ("iRAT 3 (of 10)"), tRAT and
                                   total, only the RATs ready (results.py): the table greys
                                   out the rest
    POST /courses/<id>/scores/settings   (admins, the scores page's cogwheel) the tRAT's
                                   share of each RAT's total, in percent; and the best n
                                   RATs, if only those count in a student's total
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

from fastapi import APIRouter, Depends, Form, HTTPException, Request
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
    keep = [i for i, r in enumerate(table["rats"]) if r["included"]]
    head = [f"Total (%, best {table['best']} RATs)" if table["best"] else "Total (%)"]
    for i in keep:
        r = table["rats"][i]
        n = r["number"] or r["title"]
        head += [f"iRAT {n} (of {r['max']})"]
        head += [f"tRAT {n} (of {r['trat']['max']})"] if r["trat_counts"] else []
        head += [f"{r['label']} total (%)"]
    w.writerow(["student_id", "name", "login", "team"] + head)
    blank = lambda v: "" if v is None else v                      # noqa: E731
    for s in table["students"]:
        row = [s["id"], s["name"], s["login"], s["team"] or "", blank(s["total"])]
        for i in keep:
            cell = s["cells"][i]
            row += [blank(cell["irat"])]
            row += [blank(cell["trat"])] if table["rats"][i]["trat_counts"] else []
            row += [blank(cell["total"])]
        w.writerow(row)
    for i in keep:
        c.store.update_rat(table["rats"][i]["id"], exported=now())
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{course_id}_scores.csv"'})


@router.post("/courses/{course_id}/scores/settings")
def scores_settings(request: Request, course_id: str, trat: str = Form(...), best: str = Form("")):
    """`trat`: the tRAT's percent of each RAT's total (the iRAT has the rest). `best`: a
    student's total is over their best n RATs; empty, over all of them. A download made
    before is out of date afterwards."""
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    if not trat.strip().isdigit() or not 0 <= int(trat) <= 100:
        raise HTTPException(422, "The tRAT's share is a whole number from 0 to 100")
    if best.strip() and (not best.strip().isdigit() or not 1 <= int(best) <= 99):
        raise HTTPException(422, "The best RATs that count: a whole number from 1, or empty for all of them")
    new = {"trat_weight": int(trat), "best_rats": int(best) if best.strip() else None}
    changed = {k: v for k, v in new.items() if course[k] != v}
    if changed:
        c.store.update_course(course_id, user["id"], **changed)
        for v in c.rats.all(course_id):
            if v.row["exported"]:
                c.store.update_rat(v.id, scores_changed=now())
    return back(f"/courses/{course_id}/scores")


@router.post("/rats/{rat_id}/in-scores")
def in_scores(request: Request, rat_id: str, include: int = Form(...)):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    c.store.set_in_scores(view.id, bool(include), require_user(request)["id"])
    return back(f"/courses/{view.course_id}/scores")
