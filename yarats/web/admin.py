"""Running a course: its staff and its RATs (course admins), and courses (site admins).

    /courses/<id>/staff       add a TA or admin, change a role, remove, new password link
    /courses/<id>/rats/new    add a RAT from its file (and, until sheets are built in the
                              site, the answer key of sheets built with yarats-build)
    /admin/courses            create a course and its first admin (site admins)

Adding someone who has no account creates one and gives a one-time link (shown
once) for them to set a password. An admin can make a new link only for someone
who works on no course they don't administer, so no admin can take over an
account that reaches further than their own courses.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from ..key import AnswerKey
from ..ratfile import RatFileError, parse_rat
from .auth import ROLES, csrf_protect, new_invite, require_site_admin, role_in
from .context import ctx
from .rats import course_slug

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
    return RedirectResponse(f"/rats/{rat.id}" if key else f"/courses/{course_id}", status_code=303)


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
