"""HTML pages.

At a PC (desk.html): Start (upload scans), Reading uploads, Sheets (sections and
progress), Review (one flagged sheet at a time), How to scan. Forms post here for
uploads, Mark as 0 / Sheet missing, and assigning a page nobody could identify.
On a phone (base.html): Scan, one sheet, Enter by hand. Plus the CSV and images.
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from ..sheet_ids import is_valid, normalise
from .context import Context, ctx
from .status import Section, Status
from .uploads import MAX_PDF, UploadError

router = APIRouter()


def page(request: Request, c: Context, name: str, **values):
    return c.templates.TemplateResponse(request, name, {"rat": c.rat, "course": c.rat.course, **values})


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# ---- at a PC ---------------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def start_page(request: Request, error: str = ""):
    c = ctx(request)
    states = c.sheets.states()
    return page(request, c, "start.html", progress=c.sheets.progress(states), error=error,
                reading=[u for u in c.store.uploads() if u["state"] == "reading"])


@router.post("/uploads")
def upload_pdfs(request: Request, files: list[UploadFile] = File(...)):
    c = ctx(request)
    ids, errors = [], []
    for f in files:
        if not f.filename:
            continue
        data = f.file.read(MAX_PDF + 1)
        if len(data) > MAX_PDF:
            errors.append(f"{f.filename} is larger than {MAX_PDF // 2**20} MB")
            continue
        try:
            ids.append(c.uploads.add(f.filename, data))
        except UploadError as e:
            errors.append(str(e))
    if not ids:
        return back("/?error=" + (" · ".join(errors) or "Choose one or more PDF files."))
    url = "/uploads?ids=" + ",".join(map(str, ids))
    return back(url + ("&error=" + " · ".join(errors) if errors else ""))


@router.get("/uploads", response_class=HTMLResponse)
def uploads_page(request: Request, ids: str = "", error: str = ""):
    c = ctx(request)
    wanted = {int(i) for i in ids.split(",") if i.strip().isdigit()}
    rows = [u for u in c.store.uploads() if not wanted or u["id"] in wanted]
    return page(request, c, "uploads.html", uploads=rows, ids=ids, error=error)


@router.get("/sheets", response_class=HTMLResponse)
def sheets_page(request: Request, reviewed: int = 0):
    c = ctx(request)
    states = c.sheets.states()
    sections = c.sheets.sections(states)
    unassigned = [p for p in c.store.pages("unreadable") if not p["assigned"]]
    return page(request, c, "sheets.html", progress=c.sheets.progress(states), sections=sections,
                titles={s.value: s.title for s in Section}, reviewed=reviewed,
                unreadable=unassigned, unknown=c.store.pages("unknown"), backs=c.store.pages("no_sheet"),
                duplicates=c.store.pages("duplicate"), uploads=c.store.uploads(),
                not_scanned=sections[Section.NOT_SCANNED.value])


@router.get("/review")
def review_next(request: Request, after: str = ""):
    """The next flagged sheet that isn't finished (by surname, after `after`)."""
    c = ctx(request)
    states = c.sheets.states()
    order = c.sheets.flagged_order(states)
    done = {st["sheet_id"] for st in states if st["status"] == Status.DONE.value}
    start = order.index(after) + 1 if after in order else 0
    for sid in order[start:] + order[:start]:
        if sid not in done:
            return back(f"/review/{sid}")
    return back("/sheets?reviewed=1")


@router.get("/review/{sid}", response_class=HTMLResponse)
def review_page(request: Request, sid: str):
    c = ctx(request)
    sid = c.known(sid)
    states = c.sheets.states()
    order = c.sheets.flagged_order(states)
    i = order.index(sid) if sid in order else None
    return page(request, c, "review.html", sid=sid, progress=c.sheets.progress(states),
                index=None if i is None else i + 1, total=len(order),
                prev=order[i - 1] if i else None,
                next=order[i + 1] if i is not None and i + 1 < len(order) else None)


@router.post("/sheet/{sid}/no-sheet")
def mark_no_sheet(request: Request, sid: str, kind: str = Form(...), points: str = Form("")):
    """Not scanned: Mark as 0, or Sheet missing with the score entered by hand."""
    c = ctx(request)
    sid = c.known(sid)
    if c.store.latest_scan(sid):
        raise HTTPException(409, "This sheet has been scanned")
    top = len(c.sheets[sid].questions)
    if kind == "zero":
        c.store.set_no_sheet(sid, "zero", 0)
    elif kind == "score" and points.strip().isdigit() and 0 <= int(points) <= top:
        c.store.set_no_sheet(sid, "score", int(points))
    else:
        raise HTTPException(422, f"The score must be a whole number from 0 to {top}")
    return back("/sheets#not_scanned")


@router.post("/sheet/{sid}/no-sheet/undo")
def undo_no_sheet(request: Request, sid: str):
    c = ctx(request)
    c.store.clear_no_sheet(c.known(sid))
    return back("/sheets#no_sheet")


@router.post("/pages/{page_id}/assign")
def assign_page(request: Request, page_id: int, sheet_id: str = Form(...)):
    """Whose sheet an unreadable page is: read it again with that id, then review it."""
    c = ctx(request)
    sid = c.known(sheet_id)
    pg = c.store.page(page_id)
    if pg is None or pg["outcome"] != "unreadable":
        raise HTTPException(404, "No such page")
    c.uploads.assign(page_id, sid)
    return back(f"/review/{sid}")


@router.get("/help/scanning", response_class=HTMLResponse)
def scanning_help(request: Request):
    c = ctx(request)
    return page(request, c, "help_scanning.html")


# ---- on a phone ------------------------------------------------------------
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
            return back(f"/sheet/{sid}")
        error = ("That isn't a valid sheet ID. Check the characters printed under the QR code "
                 "(beside it on older sheets)." if not is_valid(sid)
                 else "That sheet ID isn't part of this RAT.")
    missing = sorted((s for s in c.sheets.states() if s["status"] == "not_scanned"),
                     key=lambda s: s["student"]["name"])
    return page(request, c, "manual.html", missing=missing, error=error, q=q)


# ---- files -------------------------------------------------------------------
@router.get("/export.csv")
def export_csv(request: Request):
    """For the lecturer (and later Canvas): points per student."""
    c = ctx(request)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["student_id", "name", "student_no", "team", "sheet_id", "status",
                "irat_points", "irat_max", "pending_rows", "section", "note"])
    for s in c.sheets.states():
        st = s["student"]
        scanned = s["status"] != "not_scanned"
        w.writerow([st["id"], st["name"], st["student_no"], st["team"], s["sheet_id_display"],
                    s["status"], s["points"] if scanned else "", s["max_points"],
                    " ".join(map(str, s["pending"])) if scanned and not s["no_sheet"] else "",
                    s["section"], s["status_label"] if s["section"] in ("blank", "no_sheet") else ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{c.rat.id}_irat.csv"'})


@router.get("/media/{name}")
def media_file(request: Request, name: str):
    path = ctx(request).media.path(name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
