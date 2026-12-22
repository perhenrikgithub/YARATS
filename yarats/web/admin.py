"""Running a course: its staff and its RATs (course admins), and courses.

    /courses/<id>/staff       who works on the course (its TAs may look); its admins add
                              or remove a TA and make new password links; site admins
                              also make, change and remove admins
    /courses/<id>/students    the roster: upload the Canvas group roster, see what changes,
                              confirm (teams change, new students join, others leave)
    /rats/<id>/build          build the RAT's sheets (all, or only students without one)
    /admin/courses            create a course (the form is on the home page): a course admin
                              becomes its admin and goes to its page, where a checklist leads
                              them through setting it up; a site admin may name its first admin
    /courses/<id>/archive     archive a course a day from now (its admins): RATs kept,
                              students' data deleted, its TAs taken off it
    /courses/<id>/delete      delete a course a day from now (site admins); /keep undoes either
    /admin/accounts           every account and its roles (site admins), read-only

An account exists while it works on a course: taken off its last one (removed from
the staff, or the course archived or deleted), it is deleted, since there is nothing
to keep it for. Adding the person again makes a new account. Site admins' accounts
stay.

One account can work on any number of courses, with a role on each (admin or TA):
a TA on two courses sees both on the home page, and loses only the role on a course
that is archived.

Adding someone who has no account creates one and gives a one-time link (shown
once) for them to set a password. A course admin can make a link only for a TA who
works on no course they don't administer, so no admin can take over an account that
reaches further than their own courses, or another admin's (auth.may_set_password).
A link is checked the same way when it is used, so it stops working once its maker
could no longer make it. An account on no course at all (made by adduser) is put on
one by a site admin only, and only someone on the course's staff can be changed or
removed there.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from ..ratfile import RatFileError, Student, load_roster
from .auth import (
    ROLES,
    can_create,
    csrf_protect,
    may_set_password,
    new_invite,
    require_site_admin,
    require_user,
    role_in,
    same_origin,
    tidy_name,
)
from .context import ctx
from .courses import DEFAULT_ICON, ICONS, drop_rosters, pending_roster
from .limits import disk_full
from .ratdoc import rat_problems
from .rats import course_slug
from .sheets import surname_key
from .views import home_page, public_url

router = APIRouter(dependencies=[Depends(csrf_protect)])
MAX_FILE = 5 * 1024 * 1024


def _staff_page(request: Request, course_id: str, status: int = 200, **values) -> HTMLResponse:
    c = ctx(request)
    course, user = c.course(request, course_id)
    return c.templates.TemplateResponse(request, "staff.html", {
        "course": course, "staff": c.store.staff(course_id), "me": user, "roles": ROLES,
        "manage": role_in(c.store, user, course_id) == "admin",
        "staff_courses": {uid: len(rows) for uid, rows in c.store.all_roles().items()},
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
    email, name = email.strip().lower(), tidy_name(name)
    if role not in ROLES or "@" not in email:
        return _staff_page(request, course_id, 422, error="Give an e-mail address and a role.")
    if role == "admin" and not me["site_admin"]:
        return _staff_page(request, course_id, 403, error="Only a site admin makes someone admin.")
    person = c.store.user_by_email(email)
    if person and not me["site_admin"] and c.store.roles(person["id"]).get(course_id) == "admin":
        return _staff_page(request, course_id, 403, error=f"{person['name']} is admin here already.")
    if person and not me["site_admin"] and not person["site_admin"] and not c.store.roles(person["id"]):
        return _staff_page(request, course_id, 403, error=f"{person['name']} has an account that is on no "
                           "course yet. Ask a site admin to add them.")
    link = None
    if person is None:
        if not name:
            return _staff_page(request, course_id, 422, error="Give the person's name too.")
        uid = c.store.add_user(email, name, by=me["id"])
        note = f"{name} has an account now. Send them this link to set a password (valid 7 days):"
    else:
        uid = person["id"]
        note = f"{person['name']} already has an account and can sign in."
    c.store.set_role(course_id, uid, role, by=me["id"])
    if person is None:
        link = new_invite(c.store, uid, me["id"])
    elif not person["password_hash"]:                # added before, by someone else, and never signed in
        if may_set_password(c.store, me, person):
            link = new_invite(c.store, uid, me["id"])
            note = (f"{person['name']} has an account but hasn't set a password yet. Send them this link "
                    "(valid 7 days):")
        else:
            note = (f"{person['name']} has an account but hasn't set a password yet, and works on courses "
                    "you don't run. Ask a site admin for a link: one they were sent before may have "
                    "stopped working.")
    return _staff_page(request, course_id, link=link and str(request.base_url).rstrip("/") + link, note=note)


@router.post("/courses/{course_id}/staff/{user_id}", response_class=HTMLResponse)
def change_staff(request: Request, course_id: str, user_id: int, role: str = Form(...)):
    """role: "admin", "ta", or "remove"."""
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    if role not in (*ROLES, "remove"):
        raise HTTPException(422, "Unknown role")
    if not me["site_admin"] and (role == "admin" or user_id in _admins(c, course_id)):
        return _staff_page(request, course_id, 403, error="Only a site admin makes someone admin, or changes "
                           "or removes an admin.")
    if role != "admin" and _admins(c, course_id) == [user_id]:
        return _staff_page(request, course_id, 409, error="A course needs at least one admin. Make someone "
                           "else admin first.")
    person = c.store.user(user_id)
    if person is None or course_id not in c.store.roles(user_id):
        raise HTTPException(404, "Not found")
    if c.store.set_role(course_id, user_id, None if role == "remove" else role, by=me["id"]):
        return _staff_page(request, course_id, note=f"{person['name']} worked on no other course, so their "
                           "account is deleted. Adding them again makes a new one.")
    return RedirectResponse(f"/courses/{course_id}/staff", status_code=303)


@router.post("/courses/{course_id}/staff/{user_id}/link", response_class=HTMLResponse)
def password_link(request: Request, course_id: str, user_id: int):
    """A new one-time link for setting a password (a forgotten password)."""
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    person = c.store.user(user_id)
    if person is None or course_id not in c.store.roles(user_id):
        raise HTTPException(404, "Not found")
    if not may_set_password(c.store, me, person):
        why = ("also works on courses you don't run"
               if any(role_in(c.store, me, cid) != "admin" for cid in c.store.roles(user_id))
               else "is an admin")
        return _staff_page(request, course_id, 403, error=f"{person['name']} {why}. Ask a site admin for a "
                           "new link.")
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
    teams: dict[str, list] = {}
    for r in students:
        if r["active"] and r["team"]:
            teams.setdefault(r["team"], []).append(r)
    return c.templates.TemplateResponse(request, "students.html", {
        "course": course, "students": students, "teams": teams,
        "no_team": [r for r in students if r["active"] and not r["team"]],
        "left": [r for r in students if not r["active"]],
        "preview": None, "error": "", **values}, status_code=status)


@router.get("/courses/{course_id}/students", response_class=HTMLResponse)
def students_page(request: Request, course_id: str):
    return _students_page(request, course_id)


def _pending(c, token: str) -> Path:
    """The roster preview `token` (deleted after ROSTER_HOURS: courses.sweep_rosters)."""
    path = pending_roster(c.data, token)
    if path is None:
        raise HTTPException(404, "Not found")
    return path


@router.post("/courses/{course_id}/students/preview", response_class=HTMLResponse)
def roster_preview(request: Request, course_id: str, roster: UploadFile = File(...)):
    """What the roster file would change, before anything is saved."""
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    if full := disk_full(c.data):
        raise HTTPException(409, full)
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
    owner = hashlib.sha256(f"{course_id} {me['id']}".encode()).hexdigest()[:16]
    drop_rosters(c.data, owner)
    token = f"{owner}-{secrets.token_urlsafe(12)}"
    pending = _pending(c, token)
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text(json.dumps({"course": course_id, "students": [s.__dict__ for s in students]}))
    return _students_page(request, course_id, preview=preview, token=token)


@router.post("/courses/{course_id}/students/apply")
def roster_apply(request: Request, course_id: str, token: str = Form(...)):
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin")
    pending = _pending(c, token)
    if not pending.is_file():
        return _students_page(request, course_id, 410,
                              error="That preview has expired. Upload the file again.")
    data = json.loads(pending.read_text())
    pending.unlink()
    if data["course"] != course_id:
        raise HTTPException(404, "Not found")
    c.store.save_students(course_id, [Student(**s) for s in data["students"]], deactivate_others=True,
                          user=me["id"])
    return RedirectResponse(f"/courses/{course_id}/students", status_code=303)


# ---- accounts (site admins) -----------------------------------------------------------
@router.get("/admin/accounts", response_class=HTMLResponse)
def accounts_page(request: Request):
    """Every account and its roles, courses being archived last (read-only: people are
    added to and removed from a course on its Staff page)."""
    require_site_admin(request)
    c = ctx(request)
    users = [u for u in c.store.users() if not u["email"].endswith("@invalid")]
    roles = {uid: sorted(rows, key=lambda r: (bool(r["archived_at"]), r["code"], r["semester"]))
             for uid, rows in c.store.all_roles().items()}
    return c.templates.TemplateResponse(request, "accounts.html", {
        "users": users, "roles": roles, "active": "accounts"})


# ---- courses (admins create and archive; site admins delete) ------------------------
@router.get("/admin/courses")
def courses_page(request: Request):
    """Courses are made on the home page now."""
    require_site_admin(request)
    return RedirectResponse("/", status_code=303)


@router.post("/admin/courses", response_class=HTMLResponse)
def create_course(request: Request, code: str = Form(""), semester: str = Form(""), name: str = Form(""),
                  icon: str = Form(DEFAULT_ICON), admin_email: str = Form(""),
                  admin_name: str = Form("")):
    me = require_user(request)
    c = ctx(request)
    if not can_create(c.store, me):
        raise HTTPException(403, "Creating a course needs the admin role on a course")
    form = {"code": code, "semester": semester, "name": name, "icon": icon,
            "admin_email": admin_email, "admin_name": admin_name}
    code, semester = code.strip().upper(), semester.strip().upper()
    cid = course_slug(code, semester)
    if not code or not semester:
        return home_page(request, 422, form=form,
                         error="Give the course code and the semester, e.g. TTM4100 and 2027V.")
    if c.store.course(cid):
        return home_page(request, 409, form=form, error=f"{code} {semester} exists already.")
    c.store.add_course(cid, code, semester, name.strip(), icon=icon if icon in ICONS else DEFAULT_ICON,
                       user=me["id"])
    if not me["site_admin"]:                        # its admin: straight to the course, to set it up
        c.store.set_role(cid, me["id"], "admin", by=me["id"])
        return RedirectResponse(f"/courses/{cid}", status_code=303)
    link, note = "", f"{code} {semester} is created."
    email = admin_email.strip().lower()
    if email:
        person = c.store.user_by_email(email)
        if person is None or not person["password_hash"]:
            uid = person["id"] if person else c.store.add_user(email, tidy_name(admin_name) or email,
                                                               by=me["id"])
            link = str(request.base_url).rstrip("/") + new_invite(c.store, uid, me["id"])
            note += f" {person['name'] if person else tidy_name(admin_name) or email} is its admin."
        else:
            uid = person["id"]
            note += f" {person['name']} is its admin."
        c.store.set_role(cid, uid, "admin", by=me["id"])
    note = note.rstrip(":") + (" Its page leads them through adding the roster and the TAs." if email else
                               " Its page leads you through adding the roster and the TAs.")
    if link:
        note += " Send them this link to set a password (valid 7 days):"
    return home_page(request, link=link, note=note)


@router.post("/courses/{course_id}/archive")
def archive_course(request: Request, course_id: str):
    """The course's admins: archived END_AFTER from now (its RATs kept, its students' data gone)."""
    c = ctx(request)
    course, me = c.course(request, course_id, need="admin")
    if course["archived_at"]:
        raise HTTPException(409, "The course is archived already")
    c.courses.schedule(course_id, "archive", me["id"])
    return RedirectResponse(f"/courses/{course_id}", status_code=303)


@router.post("/courses/{course_id}/delete")
def delete_course(request: Request, course_id: str):
    """Site admins: the course and everything in it is deleted END_AFTER from now."""
    me = require_site_admin(request)
    c = ctx(request)
    if c.store.course(course_id) is None:
        raise HTTPException(404, "Not found")
    c.courses.schedule(course_id, "delete", me["id"])
    return RedirectResponse(f"/courses/{course_id}", status_code=303)


@router.post("/courses/{course_id}/keep")
def keep_course(request: Request, course_id: str):
    """Undo archiving or deleting that hasn't happened yet (site admins and the course's admins)."""
    c = ctx(request)
    _course, me = c.course(request, course_id, need="admin", allow_archived=True)
    c.courses.keep(course_id, me["id"])
    return RedirectResponse(f"/courses/{course_id}", status_code=303)


# ---- building sheets -------------------------------------------------------------------
@router.post("/rats/{rat_id}/build")
def build_sheets(request: Request, rat_id: str, missing: int = Form(0)):
    """Build the RAT's sheets: all (no answers yet), or only students without one."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.row["delete_at"]:
        raise HTTPException(409, "This RAT is to be deleted: keep it first")
    if view.state == "draft" and rat_problems(c, view.id):
        raise HTTPException(409, "The RAT has problems to fix first: see its editor")
    try:
        c.builds.start(view.id, require_user(request)["id"], missing=bool(missing),
                       base_url=public_url(request))
    except RatFileError as e:
        raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/rats/{view.id}#sheets", status_code=303)


@router.get("/builds/{build_id}/sheets.pdf")
def build_pdf(request: Request, build_id: int):
    """A build's PDF, for the course's staff (TAs print too). Each download is noted:
    the RAT counts as printed, and the page says who downloaded it, and when."""
    c = ctx(request)
    b = c.store.build(build_id)
    if b is None:
        raise HTTPException(404, "Not found")
    view = c.rat_for(request, b["rat_id"])
    path = c.builds.pdf(build_id)
    if path is None:
        raise HTTPException(404, "Not found")
    if same_origin(request):                        # not a link on another site
        c.store.add_download(build_id, require_user(request)["id"])
    return FileResponse(path, media_type="application/pdf", filename=f"{view.id}_sheets_{build_id}.pdf")
