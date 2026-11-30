"""HTML pages for course staff.

    /                         your courses, a card each
    /courses/<id>             a course: upload scans, its RATs
    /uploads?ids=             reading uploads
    /rats/<id>                a RAT's sheets (sections and progress); /review, /close, CSV
    /review/<sheet id>        one sheet; the flagged ones one after another
    /help                     how to use the site (who can do what)
    /help/scanning            how to scan on the printers
    /help/markdown            the Markdown syntax for RATs

Forms post here for uploads, Sheet missing (mark 0) / Mark manually, assigning a page nobody
could identify, and closing a RAT (admins). Plus scan images, only for the
course's staff. Staff and RATs are managed in admin.py.
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from .auth import can_create, csrf_protect, require_course, require_user, role_in
from .context import Context, ctx
from .courses import DEFAULT_ICON, ICONS
from .db import now
from .editor import rat_problems
from .rats import RatView
from .scores import course_scores
from .status import Section, Status
from .uploads import MAX_PDF, UploadError

router = APIRouter(dependencies=[Depends(csrf_protect)])


def page(request: Request, c: Context, name: str, **values):
    return c.templates.TemplateResponse(request, name, values)


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# ---- courses and uploads ---------------------------------------------------------
def home_page(request: Request, status: int = 200, **values) -> HTMLResponse:
    """The home page: a card per course with what is left to do in its RATs, and
    (site admins and course admins) the form for creating a course, open when `values` has `form`."""
    c = ctx(request)
    user = require_user(request)
    roles = c.store.roles(user["id"])
    courses = [co for co in c.store.courses() if user["site_admin"] or co["id"] in roles]
    cards = [c.courses.card(co) for co in courses]
    return c.templates.TemplateResponse(request, "home.html", {
        "cards": [k for k in cards if not k["course"]["archived_at"]],
        "archived": [k for k in cards if k["course"]["archived_at"]], "roles": roles, "active": "courses",
        "icons": ICONS, "default_icon": DEFAULT_ICON,
        "can_create": can_create(c.store, user), "form": None, "error": "", "note": "", "link": "",
        **values}, status_code=status)


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    return home_page(request)


@router.get("/courses/{course_id}", response_class=HTMLResponse)
def course_page(request: Request, course_id: str, error: str = ""):
    c = ctx(request)
    course, user = c.course(request, course_id)
    rats = c.rats.all(course_id)
    printed = [(v, v.sheets.progress(v.sheets.states())) for v in rats if v.state == "printed"]
    scores = course_scores(c, course_id) if not course["archived_at"] else None
    return page(request, c, "course.html", course=course, printed=printed, error=error, scores=scores,
                role=role_in(c.store, user, course_id),
                drafts=[v for v in rats if v.state == "draft"],
                closed=[v for v in rats if v.state == "closed"],
                archived=[v for v in rats if v.state == "archived"],
                students=sum(1 for e in c.store.enrollments(course_id).values() if e["active"]),
                reading=[u for u in c.store.uploads([course_id]) if u["state"] == "reading"])


@router.post("/courses/{course_id}/uploads")
def upload_pdfs(request: Request, course_id: str, files: list[UploadFile] = File(...)):
    c = ctx(request)
    _course, user = c.course(request, course_id)
    ids, errors = [], []
    for f in files:
        if not f.filename:
            continue
        data = f.file.read(MAX_PDF + 1)
        if len(data) > MAX_PDF:
            errors.append(f"{f.filename} is larger than {MAX_PDF // 2**20} MB")
            continue
        try:
            ids.append(c.uploads.add(course_id, f.filename, data, user["id"]))
        except UploadError as e:
            errors.append(str(e))
    if not ids:
        return back(f"/courses/{course_id}?error=" + (" · ".join(errors) or "Choose one or more PDF files."))
    url = "/uploads?ids=" + ",".join(map(str, ids))
    return back(url + ("&error=" + " · ".join(errors) if errors else ""))


def upload_summary(c: Context, upload) -> dict:
    """What a read upload held: sheets per RAT (title, count), back sides, pages that
    couldn't be read, and pages set aside (sheets of another course or a closed RAT,
    or a QR code that isn't one of this course's sheets)."""
    pages = c.store.pages(upload_id=upload["id"])
    per_rat: dict[str, int] = {}
    for p in pages:
        if p["outcome"] in ("sheet", "duplicate") and p["rat_id"]:
            per_rat[p["rat_id"]] = per_rat.get(p["rat_id"], 0) + 1
    rats = [{"id": rid, "title": (v.rat.title if (v := c.rats.get(rid)) else rid), "sheets": n}
            for rid, n in sorted(per_rat.items(), key=lambda kv: -kv[1])]
    count = {o: sum(p["outcome"] == o for p in pages)
             for o in ("no_sheet", "unreadable", "unknown", "duplicate")}
    closed = sum(p["outcome"] == "unknown" and "which is closed" in (p["message"] or "") for p in pages)
    return {"rats": rats, "sheets": sum(per_rat.values()), "backs": count["no_sheet"],
            "unreadable": count["unreadable"], "set_aside": count["unknown"], "closed": closed,
            "duplicates": count["duplicate"]}


@router.get("/uploads", response_class=HTMLResponse)
def uploads_page(request: Request, ids: str = "", error: str = ""):
    c = ctx(request)
    user = require_user(request)
    wanted = {int(i) for i in ids.split(",") if i.strip().isdigit()}
    rows = [u for u in c.store.uploads() if (not wanted or u["id"] in wanted)
            and role_in(c.store, user, u["course_id"])]
    summaries = {u["id"]: upload_summary(c, u) for u in rows if u["state"] == "done"}
    one_course = len({u["course_id"] for u in rows}) == 1
    course = c.store.course(rows[0]["course_id"]) if one_course else None
    return page(request, c, "uploads.html", uploads=rows, ids=ids, error=error, summaries=summaries,
                course=course)


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    """How to use the site: the same for everyone, each task marked with who can do it."""
    c = ctx(request)
    user = require_user(request)
    roles = c.store.roles(user["id"])
    courses = {co["id"]: co for co in c.store.courses()}
    mine = set(roles.values()) | ({"admin", "site"} if user["site_admin"] else set())
    my_courses = [{"code": courses[cid]["code"], "semester": courses[cid]["semester"], "role": role}
                  for cid, role in sorted(roles.items()) if cid in courses]
    return page(request, c, "help.html", mine=mine, my_courses=my_courses,
                role_names={"ta": "TA", "admin": "Admin", "site": "Site admin"})


@router.get("/help/scanning", response_class=HTMLResponse)
def scanning_help(request: Request):
    require_user(request)
    return page(request, ctx(request), "help_scanning.html")


@router.get("/help/markdown", response_class=HTMLResponse)
def help_markdown(request: Request):
    require_user(request)
    return page(request, ctx(request), "help_markdown.html")


# ---- a RAT ---------------------------------------------------------------------
@router.get("/rats/{rat_id}", response_class=HTMLResponse)
def rat_page(request: Request, rat_id: str, reviewed: int = 0):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state == "archived":                    # no sheets any more: its questions, read-only
        return page(request, c, "rat_questions.html", view=view, rat=view.rat,
                    course=c.store.course(view.course_id))
    states = view.sheets.states()
    sections = view.sheets.sections(states)
    pages = c.store.pages(rat_id=view.id, course_id=view.course_id)
    builds = c.store.builds(view.id)
    return page(request, c, "sheets.html", view=view, rat=view.rat, progress=view.sheets.progress(states),
                builds=builds, building=any(b["state"] == "building" for b in builds),
                active=len(c.builds.students(view.id)),
                missing=len(c.builds.students(view.id, missing=True)) if view.state == "printed" else 0,
                answered=c.store.rat_has_answers(view.id),
                course=c.store.course(view.course_id), sections=sections,
                titles={s.value: s.title for s in Section}, reviewed=reviewed,
                role=role_in(c.store, require_user(request), view.course_id),
                unreadable=[p for p in pages if p["outcome"] == "unreadable" and not p["assigned"]],
                unknown=[p for p in pages if p["outcome"] == "unknown"],
                backs=[p for p in pages if p["outcome"] == "no_sheet"],
                problems=rat_problems(c, view.id) if view.state == "draft" else [],
                scoring=_scoring_notes(c, view, states),
                lengths={b["id"]: c.builds.length(b["id"]) for b in builds if b["state"] == "done"},
                duplicates=[p for p in pages if p["outcome"] == "duplicate"],
                not_scanned=sections[Section.NOT_SCANNED.value])


def _scoring_notes(c: Context, view: RatView, states: list[dict]) -> dict:
    """After a question's scoring was adjusted: the questions adjusted, whether the CSV
    downloaded before that is out of date, and scores entered by hand before it."""
    row = c.store.rat(view.id)
    adjusted = [(n, q) for n, q in enumerate(view.rat.irat(), 1) if q.accepted or not q.counts]
    changed = row["scores_changed"]
    marks = c.store.no_sheet(view.id) if changed else {}
    hand = [st for st in states if changed and st["no_sheet"] and st["no_sheet"]["kind"] == "score"
            and marks[st["sheet_id"]]["at"] < changed]
    return {"adjusted": adjusted, "changed": changed, "stale_csv": bool(changed and row["exported"]
                                                                       and row["exported"] <= changed),
            "hand": hand, "max": states[0]["max_points"] if states else None}


@router.get("/rats/{rat_id}/review")
def review_next(request: Request, rat_id: str, after: str = ""):
    """The next flagged sheet that isn't finished (by surname, after `after`) and that
    no other TA has open. If the only ones left are open elsewhere, the first of them."""
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    me = require_user(request)["id"]
    states = view.sheets.states()
    order = view.sheets.flagged_order(states)
    done = {st["sheet_id"] for st in states if st["status"] == Status.DONE.value}
    held = {sid for sid, h in c.store.holds().items() if h["user_id"] != me}
    start = order.index(after) + 1 if after in order else 0
    left = [sid for sid in order[start:] + order[:start] if sid not in done]
    for sid in [s for s in left if s not in held] + left:
        return back(f"/review/{sid}")
    return back(f"/rats/{view.id}?reviewed=1")


@router.post("/rats/{rat_id}/close")
def close_rat(request: Request, rat_id: str):
    """Scores are final: the RAT's scan images and uploaded PDFs are deleted (admins)."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with printed sheets can be closed")
    c.rats.close(view.id)
    return back(f"/courses/{view.course_id}")


@router.get("/rats/{rat_id}/export.csv")
def export_csv(request: Request, rat_id: str):
    """For the lecturer (and later Canvas): points per student."""
    view = ctx(request).rat_for(request, rat_id)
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
    ctx(request).store.update_rat(view.id, exported=now())
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{view.id}_irat.csv"'})


# ---- one sheet -------------------------------------------------------------------
@router.get("/review/{sid}", response_class=HTMLResponse)
def review_page(request: Request, sid: str):
    """One sheet: what the scanner saw and every row. For a flagged sheet, with its
    place in the review queue; for a sheet never scanned, for entering by hand."""
    c = ctx(request)
    view, sid = c.sheet_for(request, sid)
    me = require_user(request)["id"]
    states = view.sheets.states()
    order = view.sheets.flagged_order(states)
    i = order.index(sid) if sid in order else None
    open_elsewhere = None
    if i is not None and next(st for st in states if st["sheet_id"] == sid)["status"] != Status.DONE.value:
        hold = c.store.holds().get(sid)
        if hold and hold["user_id"] != me:
            open_elsewhere = hold["name"]               # say so; working on it anyway is allowed
        else:
            c.store.hold(sid, me)                       # others' "next sheet" skips it for 10 minutes
    return page(request, c, "review.html", sid=sid, view=view, rat=view.rat, open_elsewhere=open_elsewhere,
                course=c.store.course(view.course_id),
                progress=view.sheets.progress(states), changes=c.store.changes(sid),
                index=None if i is None else i + 1, total=len(order),
                prev=order[i - 1] if i else None,
                next=order[i + 1] if i is not None and i + 1 < len(order) else None)


def _not_scanned(request: Request, c: Context, sid: str) -> tuple[RatView, str]:
    view, sid = c.sheet_for(request, sid)
    if c.store.latest_scan(sid):
        raise HTTPException(409, "This sheet has been scanned")
    return view, sid


@router.post("/sheet/{sid}/no-sheet")
def mark_no_sheet(request: Request, sid: str, kind: str = Form(...), points: str = Form("")):
    """Not scanned: Sheet missing (mark 0), or Mark manually with the score entered by hand."""
    c = ctx(request)
    view, sid = _not_scanned(request, c, sid)
    user = require_user(request)["id"]
    top = sum(view.rat.questions[q.question_id].counts for q in view.sheets[sid].questions)
    if kind == "zero":
        c.store.set_no_sheet(sid, "zero", 0, user)
    elif kind == "score" and points.strip().isdigit() and 0 <= int(points) <= top:
        c.store.set_no_sheet(sid, "score", int(points), user)
    else:
        raise HTTPException(422, f"The score must be a whole number from 0 to {top}")
    return back(f"/rats/{view.id}#not_scanned")


@router.post("/sheet/{sid}/no-sheet/undo")
def undo_no_sheet(request: Request, sid: str):
    c = ctx(request)
    view, sid = c.sheet_for(request, sid)
    c.store.clear_no_sheet(sid, require_user(request)["id"])
    return back(f"/rats/{view.id}#no_sheet")


@router.post("/pages/{page_id}/assign")
def assign_page(request: Request, page_id: int, sheet_id: str = Form(...)):
    """Whose sheet an unreadable page is: read it again with that id, then review it."""
    c = ctx(request)
    view, sid = _not_scanned(request, c, sheet_id)
    pg = c.store.page(page_id)
    upload = c.store.upload(pg["upload_id"]) if pg else None
    if pg is None or pg["outcome"] != "unreadable" or upload["course_id"] != view.course_id:
        raise HTTPException(404, "Not found")
    c.uploads.assign(page_id, sid, require_user(request)["id"])
    return back(f"/review/{sid}")


@router.get("/media/{name}")
def media_file(request: Request, name: str):
    """A scan image, for the staff of the course it belongs to."""
    c = ctx(request)
    path = c.media.path(name)
    if path is None:
        raise HTTPException(404)
    if name.startswith("page-"):
        upload = c.store.upload(int(name.split("-")[1]))
        require_course(request, upload["course_id"] if upload else None)
    else:
        c.sheet_for(request, name.split("-")[0])
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
