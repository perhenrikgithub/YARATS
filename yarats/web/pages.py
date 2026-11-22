"""HTML pages: Start (upload scans, the RATs), Reading uploads, a RAT's sheets
(sections and progress), Review (one sheet; the flagged ones one after another),
How to scan. Forms post here for uploads, Mark as 0 / Sheet missing, assigning a
page nobody could identify, and closing a RAT. Plus a RAT's CSV and scan images.
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from .context import Context, ctx
from .rats import RatView
from .status import Section, Status
from .uploads import MAX_PDF, UploadError

router = APIRouter()


def page(request: Request, c: Context, name: str, **values):
    return c.templates.TemplateResponse(request, name, values)


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# ---- start and uploads ---------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def start_page(request: Request, error: str = ""):
    c = ctx(request)
    rats = c.rats.all()
    printed = [(v, v.sheets.progress(v.sheets.states())) for v in rats if v.state == "printed"]
    return page(request, c, "start.html", printed=printed, error=error,
                drafts=[v for v in rats if v.state == "draft"],
                closed=[v for v in rats if v.state == "closed"],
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


@router.get("/help/scanning", response_class=HTMLResponse)
def scanning_help(request: Request):
    return page(request, ctx(request), "help_scanning.html")


# ---- a RAT ---------------------------------------------------------------------
@router.get("/sheets")
def current_sheets():
    """Old address: the newest printed RAT's sheets (or the start page)."""
    return back("/rats/current")


@router.get("/rats/current")
def current_rat(request: Request):
    view = ctx(request).rats.current()
    return back(f"/rats/{view.id}" if view else "/")


@router.get("/rats/{rat_id}", response_class=HTMLResponse)
def rat_page(request: Request, rat_id: str, reviewed: int = 0):
    c = ctx(request)
    view = c.rat(rat_id)
    states = view.sheets.states()
    sections = view.sheets.sections(states)
    pages = c.store.pages(rat_id=view.id, no_rat_too=True)
    return page(request, c, "sheets.html", view=view, rat=view.rat, progress=view.sheets.progress(states),
                sections=sections, titles={s.value: s.title for s in Section}, reviewed=reviewed,
                unreadable=[p for p in pages if p["outcome"] == "unreadable" and not p["assigned"]],
                unknown=[p for p in pages if p["outcome"] == "unknown"],
                backs=[p for p in pages if p["outcome"] == "no_sheet"],
                duplicates=[p for p in pages if p["outcome"] == "duplicate"],
                not_scanned=sections[Section.NOT_SCANNED.value])


@router.get("/rats/{rat_id}/review")
def review_next(request: Request, rat_id: str, after: str = ""):
    """The next flagged sheet that isn't finished (by surname, after `after`)."""
    view = ctx(request).rat(rat_id)
    states = view.sheets.states()
    order = view.sheets.flagged_order(states)
    done = {st["sheet_id"] for st in states if st["status"] == Status.DONE.value}
    start = order.index(after) + 1 if after in order else 0
    for sid in order[start:] + order[:start]:
        if sid not in done:
            return back(f"/review/{sid}")
    return back(f"/rats/{view.id}?reviewed=1")


@router.post("/rats/{rat_id}/close")
def close_rat(request: Request, rat_id: str):
    """Scores are final: the RAT's scan images and uploaded PDFs are deleted."""
    c = ctx(request)
    view = c.rat(rat_id)
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with printed sheets can be closed")
    c.rats.close(view.id)
    return back("/")


@router.get("/rats/{rat_id}/export.csv")
def export_csv(request: Request, rat_id: str):
    """For the lecturer (and later Canvas): points per student."""
    view = ctx(request).rat(rat_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["student_id", "name", "student_no", "team", "sheet_id", "status",
                "irat_points", "irat_max", "pending_rows", "section", "note"])
    for s in view.sheets.states():
        st = s["student"]
        scanned = s["status"] != "not_scanned"
        w.writerow([st["id"], st["name"], st["student_no"], st["team"], s["sheet_id_display"],
                    s["status"], s["points"] if scanned else "", s["max_points"],
                    " ".join(map(str, s["pending"])) if scanned and not s["no_sheet"] else "",
                    s["section"], s["status_label"] if s["section"] in ("blank", "no_sheet") else ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{view.id}_irat.csv"'})


# ---- one sheet -------------------------------------------------------------------
@router.get("/review/{sid}", response_class=HTMLResponse)
def review_page(request: Request, sid: str):
    """One sheet: what the scanner saw and every row. For a flagged sheet, with its
    place in the review queue; for a sheet never scanned, for entering by hand."""
    c = ctx(request)
    view, sid = c.sheet(sid)
    states = view.sheets.states()
    order = view.sheets.flagged_order(states)
    i = order.index(sid) if sid in order else None
    return page(request, c, "review.html", sid=sid, view=view, rat=view.rat,
                progress=view.sheets.progress(states), changes=c.store.changes(sid),
                index=None if i is None else i + 1, total=len(order),
                prev=order[i - 1] if i else None,
                next=order[i + 1] if i is not None and i + 1 < len(order) else None)


@router.get("/sheet/{sid}")
def old_sheet_address(sid: str):
    return back(f"/review/{sid}")


def _not_scanned(c: Context, sid: str) -> tuple[RatView, str]:
    view, sid = c.sheet(sid)
    if c.store.latest_scan(sid):
        raise HTTPException(409, "This sheet has been scanned")
    return view, sid


@router.post("/sheet/{sid}/no-sheet")
def mark_no_sheet(request: Request, sid: str, kind: str = Form(...), points: str = Form("")):
    """Not scanned: Mark as 0, or Sheet missing with the score entered by hand."""
    c = ctx(request)
    view, sid = _not_scanned(c, sid)
    top = len(view.sheets[sid].questions)
    if kind == "zero":
        c.store.set_no_sheet(sid, "zero", 0)
    elif kind == "score" and points.strip().isdigit() and 0 <= int(points) <= top:
        c.store.set_no_sheet(sid, "score", int(points))
    else:
        raise HTTPException(422, f"The score must be a whole number from 0 to {top}")
    return back(f"/rats/{view.id}#not_scanned")


@router.post("/sheet/{sid}/no-sheet/undo")
def undo_no_sheet(request: Request, sid: str):
    c = ctx(request)
    view, sid = c.sheet(sid)
    c.store.clear_no_sheet(sid)
    return back(f"/rats/{view.id}#no_sheet")


@router.post("/pages/{page_id}/assign")
def assign_page(request: Request, page_id: int, sheet_id: str = Form(...)):
    """Whose sheet an unreadable page is: read it again with that id, then review it."""
    c = ctx(request)
    _view, sid = _not_scanned(c, sheet_id)
    pg = c.store.page(page_id)
    if pg is None or pg["outcome"] != "unreadable":
        raise HTTPException(404, "No such page")
    c.uploads.assign(page_id, sid)
    return back(f"/review/{sid}")


@router.get("/media/{name}")
def media_file(request: Request, name: str):
    path = ctx(request).media.path(name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
