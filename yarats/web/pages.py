"""HTML pages for course staff.

    /                         your courses, a card each
    /courses/<id>             a course: upload scans, its RATs
    /uploads?ids=             reading uploads
    /rats/<id>                a RAT's sheets (sections and progress); /review, /close, CSV
    /review/<sheet id>        one sheet; the flagged ones one after another
    /help                     how to use the site (who can do what)
    /help/scanning            how to scan on the printers
    /help/markdown            drafting RATs in a text editor: the Markdown syntax (admins:
                              those who write RATs); /help/markdown/template.md
    /help/site                keeping the site running (admins; site admins also see its
                              status: version, last backup, disk, the recovery key)

Forms post here for uploads, Give 0 (one, or all) / Mark manually (a sheet that never came in),
assigning a page nobody could identify, and closing a RAT (admins and TAs, once its
sheets are all finished). Plus scan images, only for the
course's staff. Staff and RATs are managed in admin.py.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from ..qrkey import keyring
from ..ratmd import template
from .auth import csrf_protect, require_course, require_user, role_in, same_origin
from .backup import last_status as last_backup
from .context import Context, ctx
from .db import now
from .ratdoc import confirm_words, in_use, rat_problems
from .rats import RatView
from .results import course_scores
from .status import Section, Status
from .uploads import MAX_PDF, UploadError
from .views import back, csv_download, flash, home_page, page, take_flash
from .workflow import stage

router = APIRouter(dependencies=[Depends(csrf_protect)])


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# ---- courses and uploads ---------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    return home_page(request)


@router.get("/courses/{course_id}", response_class=HTMLResponse)
def course_page(request: Request, course_id: str):
    c = ctx(request)
    course, user = c.course(request, course_id)
    error = take_flash(request)                     # an upload that was refused
    rats = c.rats.all(course_id)
    cards = []                                      # every RAT not closed (drafts too), by number
    for v in [v for v in rats if v.state in ("printed", "draft")]:
        states = v.sheets.states() if v.state == "printed" else []
        cards.append((v, stage(c.store, v, states), v.sheets.progress(states) if states else None))
    printed = [v for v in rats if v.state == "printed"]
    scores = course_scores(c, course_id) if not course["archived_at"] else None
    role = role_in(c.store, user, course_id)
    setup = c.courses.setup(course_id) if role == "admin" and not course["archived_at"] else None
    return page(request, c, "course.html", course=course, cards=cards, printed=printed, error=error,
                scores=scores, setup=setup, role=role,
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
    if errors or not ids:
        flash(request, " · ".join(errors) or "Choose one or more PDF files.")
    if not ids:
        return back(f"/courses/{course_id}")
    return back("/uploads?ids=" + ",".join(map(str, ids)))


@router.get("/uploads", response_class=HTMLResponse)
def uploads_page(request: Request, ids: str = ""):
    c = ctx(request)
    user = require_user(request)
    error = take_flash(request)                     # files of the upload that were refused
    wanted = {int(i) for i in ids.split(",") if i.strip().isdecimal()}
    rows = [u for u in c.store.uploads() if (not wanted or u["id"] in wanted)
            and role_in(c.store, user, u["course_id"])]
    summaries = {u["id"]: c.uploads.summary(u) for u in rows if u["state"] == "done"}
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
    my_courses = [{"id": cid, "code": courses[cid]["code"], "semester": courses[cid]["semester"],
                   "role": role} for cid, role in sorted(roles.items()) if cid in courses]
    live = [co for co in my_courses if not courses[co["id"]]["archived_at"]]
    course_url = f"/courses/{live[0]['id']}" if len(live) == 1 else "/"     # "the course page" links here
    return page(request, c, "help.html", mine=mine, my_courses=my_courses, course_url=course_url,
                role_names={"ta": "TA", "admin": "Admin", "site": "Site admin"})


@router.get("/help/scanning", response_class=HTMLResponse)
def scanning_help(request: Request):
    require_user(request)
    return page(request, ctx(request), "help_scanning.html")


def _writer(request: Request):
    """Those who write RATs: admins of a course, and site admins (others get a 404)."""
    user = require_user(request)
    c = ctx(request)
    if not user["site_admin"] and "admin" not in c.store.roles(user["id"]).values():
        raise HTTPException(404, "Not found")
    return c


@router.get("/help/markdown", response_class=HTMLResponse)
def help_markdown(request: Request):
    return page(request, _writer(request), "help_markdown.html")


@router.get("/help/site", response_class=HTMLResponse)
def help_site(request: Request):
    """Keeping the site running: who does what, each semester, each year, when something
    goes wrong. Site admins also see the site's status."""
    c = _writer(request)
    status = None
    if require_user(request)["site_admin"]:
        disk = shutil.disk_usage(c.data)
        db = c.data / "yarats.db"
        backup = last_backup(c.data)
        status = {"version": os.environ.get("YARATS_VERSION") or "not set (a copy run by hand)",
                  "backup": backup, "free": disk.free, "total": disk.total,
                  "backup_hours": (datetime.now(timezone.utc) - datetime.fromisoformat(backup["at"]))
                  .total_seconds() / 3600 if backup else None,
                  "db": db.stat().st_size if db.exists() else 0, "recovery": _recovery(c)}
    return page(request, c, "help_site.html", state=status,
                repo=os.environ.get("YARATS_REPO_URL", ""), contact=os.environ.get("YARATS_CONTACT", ""))


def _recovery(c: Context) -> dict:
    """The recovery key (qrkey.py): its newest key, and when it was last downloaded
    (the log says up to which key: "downloaded (keys 1-2)")."""
    ring = keyring(c.data)
    last = next(iter(c.store.audit("recovery_key")), None)
    upto = re.search(r"keys 1-(\d+)", last["new"] or "") if last else None
    return {"keys": len(ring.keys), "created": ring.created(ring.newest), "last": last,
            "current": bool(upto and int(upto.group(1)) >= ring.newest)}


@router.get("/help/markdown/template.md")
def help_markdown_template(request: Request):
    """The Markdown template without a course (the course page has one with the course's name)."""
    _writer(request)
    return Response(template(), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="rat.md"'})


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
    steps = stage(c.store, view, states)
    return page(request, c, "sheets.html", view=view, rat=view.rat, progress=view.sheets.progress(states),
                builds=builds, building=any(b["state"] == "building" for b in builds),
                build_progress=next((c.builds.progress(b["id"]) for b in builds if b["state"] == "building"),
                                    None),
                trat=c.trat.summary(view), teams=c.builds.teams(view.id) if view.state != "draft" else [],
                stage=steps, downloads=steps["downloads"],
                discardable=view.state != "draft" and not in_use(c, view.id),
                confirm_words=confirm_words(view.row),
                notice=take_flash(request),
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
                pages_in=any(p["rat_id"] == view.id for p in pages),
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
    held = {sid for sid, h in c.store.holds().items() if h["user_id"] != me}
    sid = view.sheets.next_flagged(view.sheets.states(), after, held)
    if sid:
        return back(f"/review/{sid}")
    return back(f"/rats/{view.id}?reviewed=1")


@router.post("/rats/{rat_id}/close")
def close_rat(request: Request, rat_id: str):
    """Scores are final: the RAT's scan images and uploaded PDFs are deleted (admins and
    TAs). Only once every sheet is finished and the tRAT closed or cancelled
    (workflow.stage's `closable`)."""
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with printed sheets can be closed")
    why = stage(c.store, view)["closable"]
    if why:
        raise HTTPException(409, f"The RAT can't be closed yet: {why[0].lower() + why[1:]}")
    c.rats.close(view.id, require_user(request)["id"])
    return back(f"/courses/{view.course_id}")


@router.get("/rats/{rat_id}/export.csv")
def export_csv(request: Request, rat_id: str):
    """For the lecturer (and later Canvas): points per student."""
    view = ctx(request).rat_for(request, rat_id)
    rows = [["student_id", "name", "student_no", "team", "sheet_id", "status",
             "irat_points", "irat_max", "pending_rows", "section", "note"]]
    for s in view.sheets.states():
        st = s["student"]
        scanned = s["status"] != "not_scanned"
        rows.append([st["id"], st["name"], st["student_no"], st["team"], s["sheet_id_display"],
                     s["status"], s["points"] if scanned else "", s["max_points"],
                     " ".join(map(str, s["pending"])) if scanned and not s["no_sheet"] else "",
                     s["section"], s["status_label"] if s["section"] in ("blank", "no_sheet") else ""])
    if same_origin(request):                        # not a link on another site
        ctx(request).store.update_rat(view.id, exported=now())
    return csv_download(rows, f"{view.id}_irat.csv")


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
        elif same_origin(request):                      # not a link on another site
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
    """Not scanned: Give 0 ("absent": no sheet, 0 on the iRAT and the tRAT), or Mark
    manually with the score entered by hand ("score"). ("zero", 0 too, is from before
    the two were one button.)"""
    c = ctx(request)
    view, sid = _not_scanned(request, c, sid)
    user = require_user(request)["id"]
    top = sum(view.rat.questions[q.question_id].counts for q in view.sheets[sid].questions)
    if kind in ("absent", "zero"):
        c.store.set_no_sheet(sid, kind, 0, user)
    elif kind == "score" and points.strip().isdecimal() and 0 <= int(points) <= top:
        c.store.set_no_sheet(sid, "score", int(points), user)
    else:
        raise HTTPException(422, f"The score must be a whole number from 0 to {top}")
    return back(f"/rats/{view.id}#not_scanned")


@router.post("/rats/{rat_id}/no-sheet/all")
def give_all_zero(request: Request, rat_id: str):
    """Give 0 to every student still without a sheet (Not scanned): Give 0 for all."""
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with printed sheets, not closed, has sheets to give 0")
    user = require_user(request)["id"]
    for st in view.sheets.states():
        if st["status"] == Status.NOT_SCANNED.value:
            c.store.set_no_sheet(st["sheet_id"], "absent", 0, user)
    return back(f"/rats/{view.id}#no_sheet")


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
