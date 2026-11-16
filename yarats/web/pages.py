"""HTML pages: Sheets (list), Scan, one sheet, Enter by hand, CSV export, photos."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from ..sheet_ids import is_valid, normalise
from .context import Context, ctx

router = APIRouter()


def page(request: Request, c: Context, name: str, **values):
    return c.templates.TemplateResponse(request, name, {"rat": c.rat, "course": c.rat.course, **values})


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@router.get("/", response_class=HTMLResponse)
def sheets_page(request: Request):
    c = ctx(request)
    states = c.sheets.states()
    return page(request, c, "index.html", sheets=c.sheets.listed(states), progress=c.sheets.progress(states))


@router.get("/scan", response_class=HTMLResponse)
def scan_page(request: Request):
    c = ctx(request)
    return page(request, c, "scan.html", progress=c.sheets.progress(c.sheets.states()))


@router.get("/sheet/{sid}", response_class=HTMLResponse)
def sheet_page(request: Request, sid: str):
    c = ctx(request)
    sid = c.known(sid)
    return page(request, c, "sheet.html", sid=sid, state=c.sheets.state(sid), changes=c.store.changes(sid))


@router.get("/manual", response_class=HTMLResponse)
def manual_page(request: Request, q: str = ""):
    c = ctx(request)
    error = None
    if q:
        sid = normalise(q)
        if is_valid(sid) and sid in c.sheets:
            return RedirectResponse(f"/sheet/{sid}", status_code=303)
        error = ("That isn't a valid sheet ID. Check the characters printed under the QR code "
                 "(beside it on older sheets)." if not is_valid(sid)
                 else "That sheet ID isn't part of this RAT.")
    missing = sorted((s for s in c.sheets.states() if s["status"] == "not_scanned"),
                     key=lambda s: s["student"]["name"])
    return page(request, c, "manual.html", missing=missing, error=error, q=q)


@router.get("/export.csv")
def export_csv(request: Request):
    """For the lecturer (and later Canvas): points per student."""
    c = ctx(request)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["student_id", "name", "student_no", "team", "sheet_id", "status",
                "irat_points", "irat_max", "pending_rows"])
    for s in c.sheets.states():
        st = s["student"]
        scanned = s["status"] != "not_scanned"
        w.writerow([st["id"], st["name"], st["student_no"], st["team"], s["sheet_id_display"],
                    s["status"], s["points"] if scanned else "", s["max_points"],
                    " ".join(map(str, s["pending"])) if scanned else ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{c.rat.id}_irat.csv"'})


@router.get("/media/{name}")
def media_file(request: Request, name: str):
    path = ctx(request).media.path(name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
