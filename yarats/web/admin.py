"""Running a course: its staff and its RATs (course admins), and courses (site admins).

    /courses/<id>/staff       add a TA or admin, change a role, remove, new password link
    /courses/<id>/students    the roster: upload the Canvas group roster, see what changes,
                              confirm (teams change, new students join, others leave)
    /courses/<id>/rats/new    add a RAT from its file (and, for sheets built outside the
                              site with yarats-build, their answer key)
    /rats/<id>/build          build the RAT's sheets (all, or only students without one)
    /admin/courses            create a course and its first admin (site admins)

Adding someone who has no account creates one and gives a one-time link (shown
once) for them to set a password. An admin can make a new link only for someone
who works on no course they don't administer, so no admin can take over an
account that reaches further than their own courses.
"""
from __future__ import annotations

import json
import secrets
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from ..key import AnswerKey
from ..ratfile import RatFileError, Student, load_roster, parse_rat
from .auth import ROLES, csrf_protect, new_invite, require_site_admin, require_user, role_in
from .context import ctx
from .rats import course_slug
from .sheets import surname_key

router = APIRouter(dependencies=[Depends(csrf_protect)])
MAX_FILE = 5 * 1024 * 1024


def _staff_page(request: Request, course_id: str, status: int = 200, **values) -> HTMLResponse:
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    return c.templates.TemplateResponse(request, "staff.html", {
        "course": course, "staff": c.store.staff(course_id), "me": user, "roles": ROLES,
        "link": None, "error": "", "note": "", **values}, status_code=status)


def _admins(c, course_id: str) -> list[int]:
    return [s["id"] for s in c.store.staff(course_id) if s["role"] == "admin"]


@router.get("/courses/{course_id}/staff", response_class=HTMLResponse)
def staff_page(request: Request, course_id: str):
    return _staff_page(request, course_id)


@router.post("/courses/{course_id}/staff", response_class=HTMLResponse)
def add_staff(request: Request, course_id: str, email: str = Form(""), name: str = Form(""),
              role: str = Form("ta")):
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    email, name = email.strip().lower(), name.strip()
    if role not in ROLES or "@" not in email:
        return _staff_page(request, course_id, 422, error="Give an e-mail address and a role.")
    person = c.store.user_by_email(email)
    link = None
    if person is None:
        if not name:
            return _staff_page(request, course_id, 422, error="Give the person's name too.")
        uid = c.store.add_user(email, name)
        link = new_invite(c.store, uid, me["id"])
        note = f"{name} has an account now. Send them this link to set a password (valid 7 days):"
    else:
        uid = person["id"]
        note = f"{person['name']} already has an account and can sign in."
    c.store.set_role(course_id, uid, role)
    return _staff_page(request, course_id, link=link and str(request.base_url).rstrip("/") + link, note=note)


@router.post("/courses/{course_id}/staff/{user_id}", response_class=HTMLResponse)
def change_staff(request: Request, course_id: str, user_id: int, role: str = Form(...)):
    """role: "admin", "ta", or "remove"."""
    c = ctx(request)
    c.course(request, course_id, need="admin")
    if role not in (*ROLES, "remove"):
        raise HTTPException(422, "Unknown role")
    if role != "admin" and _admins(c, course_id) == [user_id]:
        return _staff_page(request, course_id, 409, error="A course needs at least one admin. Make someone "
                           "else admin first.")
    c.store.set_role(course_id, user_id, None if role == "remove" else role)
    return RedirectResponse(f"/courses/{course_id}/staff", status_code=303)


@router.post("/courses/{course_id}/staff/{user_id}/link", response_class=HTMLResponse)
def password_link(request: Request, course_id: str, user_id: int):
    """A new one-time link for setting a password (a forgotten password)."""
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    person = c.store.user(user_id)
    if person is None or course_id not in c.store.roles(user_id):
        raise HTTPException(404, "Not found")
    reaches = set(c.store.roles(user_id))
    if not me["site_admin"] and (person["site_admin"] or any(role_in(c.store, me, cid) != "admin"
                                                             for cid in reaches)):
        return _staff_page(request, course_id, 403, error=f"{person['name']} also works on courses you "
                           "don't run. Ask a site admin for a new link.")
    link = str(request.base_url).rstrip("/") + new_invite(c.store, user_id, me["id"])
    return _staff_page(request, course_id, link=link,
                       note=f"Send {person['name']} this link to set a new password (valid 7 days). "
                            "Their old password works until they use it.")


# ---- students ------------------------------------------------------------------------
def _students_page(request: Request, course_id: str, status: int = 200, **values) -> HTMLResponse:
    c = ctx(request)
    course, _user = c.course(request, course_id, need="admin")
    students = sorted(c.store.enrollments(course_id).values(),
                      key=lambda r: (not r["active"], Student("", "", "", r["team"]).team_sort_key,
                                     surname_key(r["name"])))
    return c.templates.TemplateResponse(request, "students.html", {
        "course": course, "students": students, "preview": None, "error": "", **values}, status_code=status)


@router.get("/courses/{course_id}/students", response_class=HTMLResponse)
def students_page(request: Request, course_id: str):
    return _students_page(request, course_id)


def _pending(c, token: str) -> Path:
    if not token.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(404, "Not found")
    return c.data / "tmp" / f"roster-{token}.json"


@router.post("/courses/{course_id}/students/preview", response_class=HTMLResponse)
def roster_preview(request: Request, course_id: str, roster: UploadFile = File(...)):
    """What the roster file would change, before anything is saved."""
    c = ctx(request)
    c.course(request, course_id, need="admin")
    suffix = ".csv" if (roster.filename or "").lower().endswith(".csv") else ".json"
    raw = roster.file.read(MAX_FILE + 1)
    try:
        if len(raw) > MAX_FILE:
            raise RatFileError("the file is too large")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"roster{suffix}"
            path.write_bytes(raw)
            students = load_roster(path)
    except (RatFileError, KeyError, ValueError, UnicodeDecodeError) as e:
        return _students_page(request, course_id, 422, error=f"{roster.filename}: {e}")
    if not students:
        return _students_page(request, course_id, 422, error=f"{roster.filename} lists no students.")
    now = c.store.enrollments(course_id)
    ids = {s.id for s in students}
    preview = {
        "new": [s for s in students if s.id not in now or not now[s.id]["active"]],
        "moved": [(s, now[s.id]["team"]) for s in students
                  if s.id in now and now[s.id]["active"] and now[s.id]["team"] != s.team],
        "left": [r for r in now.values() if r["active"] and r["id"] not in ids],
        "same": sum(1 for s in students
                    if s.id in now and now[s.id]["active"] and now[s.id]["team"] == s.team),
        "teams": len({s.team for s in students if s.team}), "count": len(students),
        "no_team": [s for s in students if not s.team], "file": roster.filename,
    }
    token = secrets.token_urlsafe(12)
    pending = _pending(c, token)
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text(json.dumps({"course": course_id, "students": [s.__dict__ for s in students]}))
    return _students_page(request, course_id, preview=preview, token=token)


@router.post("/courses/{course_id}/students/apply")
def roster_apply(request: Request, course_id: str, token: str = Form(...)):
    c = ctx(request)
    c.course(request, course_id, need="admin")
    pending = _pending(c, token)
    if not pending.is_file():
        return _students_page(request, course_id, 410,
                              error="That preview has expired. Upload the file again.")
    data = json.loads(pending.read_text())
    pending.unlink()
    if data["course"] != course_id:
        raise HTTPException(404, "Not found")
    c.store.save_students(course_id, [Student(**s) for s in data["students"]], deactivate_others=True)
    for view in c.rats.all(course_id):
        c.rats.changed(view.id)                     # teams in the sheet lists
    return RedirectResponse(f"/courses/{course_id}/students", status_code=303)


# ---- RATs --------------------------------------------------------------------------
def _rat_page(request: Request, course_id: str, status: int = 200, error: str = "") -> HTMLResponse:
    c = ctx(request)
    course, _user = c.course(request, course_id, need="admin")
    return c.templates.TemplateResponse(request, "rat_new.html", {"course": course, "error": error},
                                        status_code=status)


@router.get("/courses/{course_id}/rats/new", response_class=HTMLResponse)
def new_rat_page(request: Request, course_id: str):
    return _rat_page(request, course_id)


def _json(upload: UploadFile) -> dict:
    data = upload.file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise RatFileError(f"{upload.filename} is too large")
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError) as e:
        raise RatFileError(f"{upload.filename} is not a JSON file ({e})") from e


@router.post("/courses/{course_id}/rats/new", response_class=HTMLResponse)
def add_rat(request: Request, course_id: str, rat_file: UploadFile = File(...),
            key_file: UploadFile | None = File(None)):
    c = ctx(request)
    course, _user = c.course(request, course_id, need="admin")
    try:
        data = _json(rat_file)
        rat = parse_rat(data)
        key = AnswerKey.from_dict(_json(key_file)) if key_file and key_file.filename else None
        if key and key.rat_id != rat.id:
            raise RatFileError(f"the answer key is for RAT {key.rat_id!r}, the RAT file is {rat.id!r}")
        data["course"] = {**(data.get("course") or {}),          # the course it is added to
                          **{f: course[f] for f in ("code", "semester", "name", "institution", "programme")}}
        c.rats.import_rat(parse_rat(data), data, course_id)
        if key:
            c.rats.import_key(key)
    except (RatFileError, KeyError, TypeError) as e:
        return _rat_page(request, course_id, 422, error=str(e))
    return RedirectResponse(f"/rats/{rat.id}", status_code=303)       # with no key: build its sheets there


# ---- courses (site admins) -----------------------------------------------------------
@router.get("/admin/courses", response_class=HTMLResponse)
def courses_page(request: Request, error: str = "", link: str = "", note: str = ""):
    require_site_admin(request)
    c = ctx(request)
    return c.templates.TemplateResponse(request, "admin_courses.html", {
        "courses": c.store.courses(), "error": error, "link": link, "note": note})


@router.post("/admin/courses", response_class=HTMLResponse)
def create_course(request: Request, code: str = Form(""), semester: str = Form(""), name: str = Form(""),
                  institution: str = Form(""), programme: str = Form(""), admin_email: str = Form(""),
                  admin_name: str = Form("")):
    me = require_site_admin(request)
    c = ctx(request)
    code, semester = code.strip().upper(), semester.strip().upper()
    cid = course_slug(code, semester)
    if not code or not semester:
        return courses_page(request, error="Give the course code and the semester, e.g. TTM4100 and 2027V.")
    if c.store.course(cid):
        return courses_page(request, error=f"{code} {semester} exists already.")
    c.store.add_course(cid, code, semester, name.strip(), institution.strip(), programme.strip())
    link, note = "", f"{code} {semester} is created."
    email = admin_email.strip().lower()
    if email:
        person = c.store.user_by_email(email)
        if person is None:
            uid = c.store.add_user(email, admin_name.strip() or email)
            link = str(request.base_url).rstrip("/") + new_invite(c.store, uid, me["id"])
            note += f" Send {admin_name.strip() or email} this link to set a password (valid 7 days):"
        else:
            uid = person["id"]
            note += f" {person['name']} is its admin."
        c.store.set_role(cid, uid, "admin")
    return courses_page(request, link=link, note=note)


# ---- building sheets -------------------------------------------------------------------
@router.post("/rats/{rat_id}/build")
def build_sheets(request: Request, rat_id: str, missing: int = Form(0)):
    """Build the RAT's sheets: all (no answers yet), or only students without one."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    try:
        c.builds.start(view.id, require_user(request)["id"], missing=bool(missing))
    except RatFileError as e:
        raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/rats/{view.id}#sheets", status_code=303)


@router.get("/builds/{build_id}/sheets.pdf")
def build_pdf(request: Request, build_id: int):
    """A build's PDF, for the course's staff (TAs print too)."""
    c = ctx(request)
    b = c.store.build(build_id)
    if b is None:
        raise HTTPException(404, "Not found")
    view = c.rat_for(request, b["rat_id"])
    path = c.builds.pdf(build_id)
    if path is None:
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="application/pdf", filename=f"{view.id}_sheets_{build_id}.pdf")
