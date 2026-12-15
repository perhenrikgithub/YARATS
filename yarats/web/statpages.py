"""A RAT's question results: how the class answered each iRAT question (yarats/stats.py),
and files of them to show in class (yarats/report).

    GET /rats/<id>/results          the page (course staff): a table of every question,
                                    then each question's options with their shares,
                                    and the Export form
    GET /rats/<id>/results.csv      the shares, one row per option (report/tables.py)
    GET /rats/<id>/answers.csv      every finished sheet: the student and the option chosen
                                    per question. For the staff only, never for the class;
                                    not for an archived RAT (its students are gone)
    GET /rats/<id>/results/export   a file for the class: ?format= pdf (default), pptx, handout, latex
                                    (zip), png (zip), csv or json, with the options of
                                    report.model.Options (questions, q, answer, chart_only,
                                    numbers, aspect). The Easy and Hard flags are for the
                                    staff: they are on the page and in the data, never on
                                    the slides or images

Shares are of the students who answered a question (blanks left out), over finished
sheets only. An archived RAT shows what was kept when its course was archived
(web/stats.py). Exports carry no names, sheet ids or teams. Nothing here writes.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from ..report import images, latex, powerpoint, tables
from ..report.model import Options, Report, pick
from ..stats import FLAGS
from .auth import csrf_protect, require_user, role_in
from .context import Context, ctx
from .ratdoc import IMAGE, image_url, images_dir
from .rats import RatView
from .stats import answer_matrix, results
from .views import csv_download, page

router = APIRouter(dependencies=[Depends(csrf_protect)])

FORMATS = {   # format -> (label on the form, file suffix, media type); the first is the default
    "pdf": ("PDF slides", "pdf", "application/pdf"),
    "pptx": ("PowerPoint", "pptx",
             "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "handout": ("PDF handout, 4 slides a page", "pdf", "application/pdf"),
    "latex": ("LaTeX source (zip)", "zip", "application/zip"),
    "png": ("Images: PNG per question (zip)", "zip", "application/zip"),
    "csv": ("Data: CSV", "csv", "text/csv"),
    "json": ("Data: JSON", "json", "application/json"),
}


def _filename(view: RatView, what: str, suffix: str) -> str:
    return f"{re.sub(r'[^A-Za-z0-9_-]+', '-', view.id).strip('-') or 'rat'}_{what}.{suffix}"


def _report(c: Context, view: RatView, res: dict, options: Options) -> Report:
    return Report(view.rat.title, pick(res["questions"], options), res["finished"], options,
                  images=images_dir(c, view.id))


@router.get("/rats/{rat_id}/results", response_class=HTMLResponse)
def results_page(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    res = results(view)
    pictures = {q.id: image_url(view.id, q.question.image) for q in res["questions"]
                if q.question.image and IMAGE.match(q.question.image)
                and (images_dir(c, view.id) / q.question.image).is_file()}
    return page(request, c, "results.html", view=view, rat=view.rat, course=c.store.course(view.course_id),
                res=res, flags=FLAGS, formats=FORMATS, pictures=pictures,
                role=role_in(c.store, require_user(request), view.course_id))


@router.get("/rats/{rat_id}/results.csv")
def results_csv(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    report = _report(c, view, results(view), Options())
    return csv_download(tables.rows(report), _filename(view, "results", "csv"))


@router.get("/rats/{rat_id}/answers.csv")
def answers_csv(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state not in ("printed", "closed"):
        raise HTTPException(404, "Not found")
    states = view.sheets.states()
    return csv_download(answer_matrix(view, results(view, states)["questions"], states),
                        _filename(view, "answers", "csv"))


@router.get("/rats/{rat_id}/results/export")
def export(request: Request, rat_id: str, format: str = "pdf", questions: str = "all",
           q: list[str] = Query(default=[]), answer: str = "reveal", chart_only: int = 0,
           numbers: str = "percent", aspect: str = "16:9"):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if format not in FORMATS:
        raise HTTPException(422, "Pick a format for the file")
    try:
        options = Options(questions, tuple(q), answer, not chart_only, numbers, aspect)
    except ValueError as e:
        raise HTTPException(422, f"The export's options don't fit: {e}") from None
    res = results(view)
    if not res["finished"]:
        raise HTTPException(409, "No finished sheets yet: there is nothing to export")
    report = _report(c, view, res, options)
    if not report.questions:
        raise HTTPException(422, "No questions fit that choice: pick other questions")
    label, suffix, media = FORMATS[format]
    if format == "csv":
        return csv_download(tables.rows(report), _filename(view, "results", "csv"))
    if format == "json":
        return JSONResponse(tables.to_json(report), headers={
            "Content-Disposition": f'attachment; filename="{_filename(view, "results", "json")}"'})
    try:
        data = (powerpoint.pptx(report) if format == "pptx"
                else latex.pdf(report, handout=format == "handout") if format in ("pdf", "handout")
                else latex.source_zip(report) if format == "latex"
                else images.figures_zip(report))
    except RuntimeError as e:                       # pdflatex missing or failed
        raise HTTPException(500, f"The {label} couldn't be made. {str(e).splitlines()[0]}") from None
    what = "handout" if format == "handout" else "figures" if format == "png" else "results"
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{_filename(view, what, suffix)}"'})
