"""Writing a RAT in the site (docs/website.md).

    POST /courses/<id>/rats/new   a new draft (the next number, one empty question),
                                  opened in the editor
    GET  /courses/<id>/rats/copy  the RATs that can be copied into the course: those of
                                  every course you are admin on, archived ones too
    POST /courses/<id>/rats/copy  copy one: a draft with the next number, its topic,
                                  questions, options and notes (no date, nothing of
                                  the old course's students)
    GET  /rats/<id>/edit          the editor; read-only for TAs and once sheets are built.
                                  Its Team RAT box: whether the RAT has a tRAT (saved
                                  with the questions)
    GET  /api/rats/<id>           the RAT as the editor edits it, with its problems
    PUT  /api/rats/<id>           save it (autosave), if nobody saved since its revision
    POST /rats/<id>/preview       build a sample sheet now, and a sample team sheet with a
                                  tRAT (LaTeX errors, lengths);
                                  GET /rats/<id>/preview.pdf is the PDF
    POST /api/rats/<id>/scoring   adjust a question's scoring once the sheets are built
                                  (more options give the point, or it doesn't count),
                                  with a reason; dry_run says what it would change
    POST /rats/<id>/unlock        back to draft: throw the built sheets away (nothing
                                  scanned, marked or scratched yet), also of a closed RAT.
                                  Once the sheets were downloaded, `confirm` must be the
                                  RAT's "RAT 4" (they may be printed and handed out)
    POST /api/rats/<id>/images    upload an image (PNG or JPG; a PDF becomes a PNG) for a question
    GET  /rats/<id>/images/<name> an image, for the course's staff
    POST /rats/<id>/delete        delete a RAT: a draft at once; one whose sheets nobody has
                                  answered a day from now (courses.py: then its sheets are
                                  thrown away). Once they were downloaded, `confirm` must be
                                  the RAT's "RAT 4", as for unlock
    POST /rats/<id>/keep          undo that, before the day is over

A RAT stays one `yarats/rat-v1` document in rats.data; the editor works on a
simpler shape that is turned into that document on every save (ratdoc.py: the shape,
its problems, copies, scoring). Problems (an empty text, no correct option, an odd
number of $, a number another RAT has) don't stop saving; they stop *Build sheets*.
"""
from __future__ import annotations

import json
import secrets
import shutil

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from ..ratfile import MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS
from ..ratmd import title_of
from .auth import csrf_protect, require_user, role_in
from .context import Context, ctx
from .courses import local_time
from .db import now
from .limits import disk_full
from .ratdoc import (
    IMAGE,
    MAX_IMAGE,
    MAX_IMAGES,
    DocError,
    RatIn,
    apply,
    confirm_words,
    confirmed,
    copy_sources,
    create_draft,
    describe,
    doc_of,
    image_ext,
    image_url,
    images_dir,
    impact,
    in_use,
    log_fixes,
    other_numbers,
    pdf_to_png,
    problems,
    rescore,
    shape,
)
from .store import Row
from .views import back, flash, public_url

router = APIRouter(dependencies=[Depends(csrf_protect)])


def _http(e: DocError) -> HTTPException:
    return HTTPException(e.status, str(e))


def _mode(c: Context, request: Request, row: Row) -> tuple[str, str]:
    """How the signed-in user may change this RAT, and if not at all, why:
    "draft" (everything), "fix" (the sheets are built: text, images and the scoring,
    nothing added, removed or moved) or "readonly"."""
    course = c.store.course(row["course_id"])
    if course["archived_at"]:
        return "readonly", "The course is archived."
    if role_in(c.store, require_user(request), row["course_id"]) != "admin":
        return "readonly", "Only the course's admins change its RATs."
    return ("draft", "") if row["state"] == "draft" else ("fix", "")


def _full_doc(c: Context, request: Request, row: Row) -> dict:
    doc = doc_of(row, json.loads(row["data"]))
    mode, why = _mode(c, request, row)
    by = c.store.user(row["updated_by"]) if row["updated_by"] else None
    doc.update(title=title_of(doc["number"], doc["topic"]), mode=mode, editable=mode != "readonly",
               locked=why, problems=problems(doc, other_numbers(c, row["course_id"], row["id"])),
               updated=row["updated"], updated_by=by["name"] if by else None, course=row["course_id"],
               answered=row["state"] != "draft" and c.store.rat_has_answers(row["id"]),
               changes=[{"at": ch["at"], "who": ch["name"], "summary": ch["summary"], "old": ch["old"],
                         "new": ch["new"], "reason": ch["reason"], "kind": ch["kind"]}
                        for ch in c.store.rat_changes(row["id"])[:100]])
    return doc


# ---- routes -------------------------------------------------------------------------
@router.post("/courses/{course_id}/rats/new")
def new_rat(request: Request, course_id: str):
    """A new draft with the next free number, opened in the editor."""
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    try:
        rat_id = create_draft(c, course, user)
    except DocError as e:
        raise _http(e) from None
    return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)


@router.get("/courses/{course_id}/rats/copy", response_class=HTMLResponse)
def copy_page(request: Request, course_id: str):
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    sources = copy_sources(c, user, course)
    groups: list[tuple[Row, list[dict]]] = []
    for r in sources:
        if not groups or groups[-1][0]["id"] != r["course"]["id"]:
            groups.append((r["course"], []))
        groups[-1][1].append(r)
    return c.templates.TemplateResponse(request, "copy_rat.html", {"course": course, "groups": groups})


@router.post("/courses/{course_id}/rats/copy")
def copy_rat(request: Request, course_id: str, source: str = Form(...)):
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    src = next((r for r in copy_sources(c, user, course) if r["id"] == source), None)
    if src is None:
        raise HTTPException(404, "Not found")
    questions = src["copies"]
    try:
        rat_id = create_draft(c, course, user, src["topic"], questions,
                              copied_from={"id": source, "where": src["where"]},
                              has_trat=src["has_trat"])
    except DocError as e:
        raise _http(e) from None
    for q in questions:
        if q.get("image") and (images_dir(c, source) / q["image"]).is_file():
            images_dir(c, rat_id).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(images_dir(c, source) / q["image"], images_dir(c, rat_id) / q["image"])
    return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)


@router.get("/rats/{rat_id}/edit", response_class=HTMLResponse)
def edit_page(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    row = c.store.rat(rat_id)
    return c.templates.TemplateResponse(request, "editor.html", {
        "view": view, "rat": view.rat, "course": c.store.course(view.course_id),
        "doc": _full_doc(c, request, row), "limits": {"questions": MAX_QUESTIONS, "min_options": MIN_OPTIONS,
                                                       "max_options": MAX_OPTIONS}})


@router.get("/api/rats/{rat_id}")
def get_rat(request: Request, rat_id: str):
    c = ctx(request)
    c.rat_for(request, rat_id)
    return _full_doc(c, request, c.store.rat(rat_id))


@router.put("/api/rats/{rat_id}")
def save_rat(request: Request, rat_id: str, body: RatIn):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    row = c.store.rat(rat_id)
    mode, why = _mode(c, request, row)
    if mode == "readonly":
        raise HTTPException(409, why)
    old = json.loads(row["data"])
    try:
        data = apply(old, body, c.store.course(view.course_id))
    except DocError as e:
        raise _http(e) from None
    user = require_user(request)
    settings = {}
    if body.team_rat is not None:
        settings = {"has_trat": body.team_rat.has}
        if mode == "fix" and any(row[k] != v for k, v in settings.items()):
            raise HTTPException(409, "The sheets are built: whether the RAT has a Team RAT is decided "
                                     "before that")
    if mode == "fix":
        if shape(data) != shape(old):
            raise HTTPException(409, "The sheets are built: questions and options can't be added, removed or "
                                     "moved, and the correct option is changed under Scoring")
        if problems(doc_of(row, data), {}):
            raise HTTPException(409, "The sheets are built: a question can't be left without text or an "
                                     "option empty, and every formula must be closed")
    if c.store.save_draft(rat_id, body.revision, data["rat"]["title"], data["rat"]["date"], body.number,
                          data, user["id"], settings if mode == "draft" else None) is None:
        now = c.store.rat(rat_id)
        by = c.store.user(now["updated_by"]) if now["updated_by"] else None
        return {"ok": False, "error": "conflict", "revision": now["revision"],
                "hint": f"{by['name'] if by else 'Someone'} saved this RAT after you opened it. "
                        "Reload to see their changes (yours since then are not saved)."}
    if mode == "fix":
        log_fixes(c, rat_id, user["id"], old, data)
    return _full_doc(c, request, c.store.rat(rat_id))


# ---- scoring, after the sheets are built ---------------------------------------------
class ScoringIn(BaseModel):
    question: str
    accepted: list[str]                 # the options that give the point
    counts: bool = True
    reason: str = Field("", max_length=1000)
    dry_run: bool = False


@router.post("/api/rats/{rat_id}/scoring")
def scoring(request: Request, rat_id: str, body: ScoringIn):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state == "draft":
        raise HTTPException(409, "Before the sheets are built, mark the correct option in the editor")
    row = c.store.rat(rat_id)
    try:
        n, q, new, nq = rescore(json.loads(row["data"]), body.question, body.accepted, body.counts,
                                body.reason)
    except DocError as e:
        raise _http(e) from None
    if not body.dry_run and not body.reason.strip():
        raise HTTPException(422, "Say why the scoring changes: the reason is kept with the change")
    effect = impact(c, view, new)
    if body.dry_run:
        return {"ok": True, "impact": effect}
    user = require_user(request)
    c.store.save_rat_data(rat_id, new, row["title"], row["date"], user["id"], scores_changed=now())
    c.store.log_rat_change(rat_id, user["id"], "scoring", f"Question {n}: scoring", body.question,
                           describe(q), describe(nq), body.reason.strip())
    return {"ok": True, "impact": effect, "doc": _full_doc(c, request, c.store.rat(rat_id))}


def _check_downloaded(c: Context, row: Row, typed: str) -> None:
    """Sheets that were downloaded may be printed and handed out: throwing them away
    needs the RAT's name typed (confirm_words), else 422."""
    if c.store.downloads(row["id"]) and not confirmed(row, typed):
        raise HTTPException(422, f"The sheets were downloaded, so they may be printed and handed out. Type "
                                 f"{confirm_words(row)} to confirm that printed sheets are to be thrown away")


@router.post("/rats/{rat_id}/unlock")
def unlock(request: Request, rat_id: str, confirm: str = Form("")):
    """Throw away built sheets nobody has answered, to change the questions again."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state not in ("printed", "closed"):
        raise HTTPException(409, "Only a RAT with built sheets can go back to draft")
    if view.row["delete_at"]:
        raise HTTPException(409, "This RAT is to be deleted: keep it first")
    _check_downloaded(c, view.row, confirm)
    try:
        build_ids = c.store.discard_sheets(rat_id)
    except ValueError:
        raise HTTPException(409, "Answers are in, so the questions stay as printed: adjust the scoring "
                                 "instead") from None
    for build_id in build_ids:
        shutil.rmtree(c.builds.folder / str(build_id), ignore_errors=True)
    c.store.log_rat_change(rat_id, require_user(request)["id"], "unlock",
                           "The built sheets were thrown away to change the questions")
    return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)


# ---- images ---------------------------------------------------------------------------
@router.post("/api/rats/{rat_id}/images")
def upload_image(request: Request, rat_id: str, image: UploadFile = File(...)):
    c = ctx(request)
    c.rat_for(request, rat_id, need="admin")
    if full := disk_full(c.data):
        raise HTTPException(409, full)
    folder = images_dir(c, rat_id)
    if folder.is_dir() and sum(1 for _ in folder.iterdir()) >= MAX_IMAGES:
        raise HTTPException(409, f"This RAT has had {MAX_IMAGES} images, the most it can keep. Copy "
                                 "its questions to a new RAT to add more")
    data = image.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, f"The image is larger than {MAX_IMAGE // 2**20} MB")
    if data.startswith(b"%PDF"):                    # a figure from a LaTeX document: its first page
        data = pdf_to_png(data)
        if data is None or len(data) > MAX_IMAGE:
            raise HTTPException(422, "The PDF couldn't be turned into an image. Save it as PNG first")
    ext = image_ext(data)
    if ext is None:
        raise HTTPException(422, "Only PNG, JPG and PDF images can be added (save others as PNG first)")
    name = f"{secrets.token_hex(8)}.{ext}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return {"name": name, "url": image_url(rat_id, name)}


@router.get("/rats/{rat_id}/images/{name}")
def get_image(request: Request, rat_id: str, name: str):
    c = ctx(request)
    c.rat_for(request, rat_id)
    path = images_dir(c, rat_id) / name
    if not IMAGE.match(name) or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="image/png" if name.endswith(".png") else "image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.post("/rats/{rat_id}/preview")
def preview(request: Request, rat_id: str):
    """One sample sheet with the real LaTeX, for the editor's *Preview sheet*."""
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if not shutil.which("pdflatex"):
        return {"ok": False, "error": "pdflatex is not installed on the server", "question": None, "log": ""}
    out = c.builds.preview(view.id, base_url=public_url(request))
    if out["ok"]:
        out["url"] = f"/rats/{view.id}/preview.pdf?v={c.builds.preview_pdf(view.id).stat().st_mtime_ns}"
    return out


@router.get("/rats/{rat_id}/preview.pdf")
def preview_pdf(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    path = c.builds.preview_pdf(view.id)
    if not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="application/pdf", headers={"Cache-Control": "no-store"})


@router.post("/rats/{rat_id}/delete")
def delete_rat(request: Request, rat_id: str, confirm: str = Form("")):
    """Delete a draft now; a RAT whose built sheets nobody has answered, marked or
    scratched a day from now (courses.Courses.delete_rat_later): until then printed
    sheets still scan, and *Keep the RAT* undoes it."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    user = require_user(request)
    if view.state not in ("draft", "printed", "closed"):
        raise HTTPException(409, "This RAT can't be deleted")
    if view.row["delete_at"]:
        raise HTTPException(409, "This RAT is to be deleted already")
    if view.state == "draft":
        c.courses.delete_rat(rat_id, user["id"])
        return RedirectResponse(f"/courses/{view.course_id}", status_code=303)
    if in_use(c, rat_id):
        raise HTTPException(409, "Sheets of this RAT are scanned, marked or scratched, so it stays")
    _check_downloaded(c, view.row, confirm)
    at = c.courses.delete_rat_later(rat_id, user["id"])
    flash(request, f"{view.rat.title} will be deleted {local_time(at)}. Until then, Keep the RAT undoes it.")
    return back(f"/rats/{rat_id}")


@router.post("/rats/{rat_id}/keep")
def keep_rat(request: Request, rat_id: str):
    """Undo deleting a RAT whose day isn't over."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.row["delete_at"]:
        c.courses.keep_rat(rat_id, require_user(request)["id"])
        flash(request, f"{view.rat.title} is kept.")
    return back(f"/rats/{rat_id}")
