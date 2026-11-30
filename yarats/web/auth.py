"""Accounts, sign-in and who may do what.

People sign in with e-mail and password (argon2 hashes). A signed session cookie
keeps them signed in for SESSION_HOURS. Nobody types a password for someone else:
adding a person (or resetting their password) makes a one-time link, valid for
INVITE_DAYS, that the admin passes on; the person sets their own password there.

Roles are per course (course_staff): "admin" (course responsible: adds staff and
RATs, closes RATs) or "ta" (uploads, reviews). A site admin may create courses and
counts as admin on every course. Someone outside a course gets 404 for its pages,
so they can't tell what exists.

Every POST carries the session's CSRF token, as a form field "csrf" (forms) or the
header X-CSRF-Token (desk.js), and SameSite=Lax cookies add a second guard.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .store import Row, Store

SESSION_HOURS = 12
INVITE_DAYS = 7
MIN_PASSWORD = 10
SAFE = {"GET", "HEAD", "OPTIONS"}
ROLES = ("admin", "ta")

_hasher = PasswordHasher()


class NotSignedIn(Exception):
    pass


# ---- passwords and links -------------------------------------------------------
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(user: Row | None, password: str) -> bool:
    if user is None or not user["password_hash"] or not user["active"]:
        _hasher.hash(password)                     # same time whether or not the account exists
        return False
    try:
        return _hasher.verify(user["password_hash"], password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_problem(password: str, again: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if password != again:
        return "The two passwords are not the same."
    return None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_invite(store: Store, user_id: int, by: int | None) -> str:
    """A one-time link (path) for setting a password; only its hash is stored."""
    token = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(days=INVITE_DAYS)).isoformat(timespec="seconds")
    store.add_invite(_digest(token), user_id, expires, by)
    return f"/invite/{token}"


# ---- who is signed in, and what they may do ---------------------------------------
def store_of(request: Request) -> Store:
    return request.app.state.yarats.store


def current_user(request: Request) -> Row | None:
    uid = request.session.get("uid")
    if uid is None:
        return None
    user = store_of(request).user(uid)
    if user is None or not user["active"] or not user["password_hash"]:
        return None
    return user


def require_user(request: Request) -> Row:
    user = current_user(request)
    if user is None:
        raise NotSignedIn()
    return user


def role_in(store: Store, user: Row, course_id: str) -> str | None:
    """"admin", "ta" or None; a site admin is admin everywhere."""
    if user["site_admin"]:
        return "admin"
    return store.roles(user["id"]).get(course_id)


def require_course(request: Request, course_id: str | None, need: str = "ta") -> Row:
    """The signed-in user, if they may work on the course as `need` ("ta" or "admin").
    Not on the course: 404 (it might as well not exist). A TA where an admin is
    needed: 403."""
    user = require_user(request)
    role = role_in(store_of(request), user, course_id) if course_id else None
    if role is None:
        raise HTTPException(404, "Not found")
    if need == "admin" and role != "admin":
        raise HTTPException(403, "Only the course's admins can do this")
    return user


def require_site_admin(request: Request) -> Row:
    user = require_user(request)
    if not user["site_admin"]:
        raise HTTPException(404, "Not found")
    return user


# ---- CSRF ------------------------------------------------------------------------
def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(24)
    return request.session["csrf"]


async def csrf_protect(request: Request) -> None:
    """Router dependency: every POST must carry the session's token."""
    if request.method in SAFE:
        return
    given = request.headers.get("x-csrf-token")
    if given is None and request.headers.get("content-type", "").startswith(
            ("application/x-www-form-urlencoded", "multipart/form-data")):
        given = (await request.form()).get("csrf")
    expected = request.session.get("csrf")
    if not given or not expected or not secrets.compare_digest(str(given), expected):
        raise HTTPException(403, "This form has expired. Reload the page and try again.")


def template_context(request: Request) -> dict:
    """For every template: the signed-in user, their role per course, and the CSRF token."""
    user = current_user(request)
    return {"user": user, "user_roles": store_of(request).roles(user["id"]) if user else {},
            "csrf": csrf_token(request)}


# ---- failed sign-ins -----------------------------------------------------------------
class Throttle:
    """At most `limit` failures per key within `window` seconds."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._failures: dict[str, deque] = defaultdict(deque)

    def blocked(self, key: str) -> bool:
        q, cutoff = self._failures[key], time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return len(q) >= self.limit

    def fail(self, key: str) -> None:
        self._failures[key].append(time.monotonic())


BY_EMAIL, BY_ADDRESS = Throttle(5, 15 * 60), Throttle(30, 15 * 60)


# ---- pages: sign in, sign out, set a password -----------------------------------------
router = APIRouter(dependencies=[Depends(csrf_protect)])         # also sign-in: no logging in someone else


def _page(request: Request, name: str, status: int = 200, **values) -> HTMLResponse:
    return request.app.state.yarats.templates.TemplateResponse(request, name, values, status_code=status)


def _safe_next(target: str) -> str:
    return target if target.startswith("/") and not target.startswith("//") else "/"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/"):
    return _page(request, "login.html", next=_safe_next(next), error="", email="")


@router.post("/login", response_class=HTMLResponse)
def login(request: Request, email: str = Form(""), password: str = Form(""), next: str = Form("/")):
    address = request.client.host if request.client else "?"
    key = email.strip().lower()
    if BY_EMAIL.blocked(key) or BY_ADDRESS.blocked(address):
        return _page(request, "login.html", 429, next=_safe_next(next), email=email,
                     error="Too many attempts. Wait a quarter of an hour and try again.")
    user = store_of(request).user_by_email(email)
    if not check_password(user, password):
        BY_EMAIL.fail(key)
        BY_ADDRESS.fail(address)
        return _page(request, "login.html", 401, next=_safe_next(next), email=email,
                     error="Wrong e-mail or password.")
    _sign_in(request, user["id"])
    return RedirectResponse(_safe_next(next), status_code=303)


def _sign_in(request: Request, user_id: int) -> None:
    request.session.clear()                       # a new session, with a new CSRF token
    request.session["uid"] = user_id
    csrf_token(request)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/invite/{token}", response_class=HTMLResponse)
def invite_page(request: Request, token: str):
    inv = store_of(request).invite(_digest(token))
    if inv is None:
        return _page(request, "set_password.html", 404, error="This link has expired or has been used. "
                     "Ask the course's admin for a new one.", person=None)
    return _page(request, "set_password.html", person=store_of(request).user(inv["user_id"]), error="")


@router.post("/invite/{token}", response_class=HTMLResponse)
def set_password(request: Request, token: str, password: str = Form(""), again: str = Form("")):
    store = store_of(request)
    inv = store.invite(_digest(token))
    if inv is None:
        return invite_page(request, token)
    person = store.user(inv["user_id"])
    problem = password_problem(password, again)
    if problem:
        return _page(request, "set_password.html", 422, person=person, error=problem)
    store.use_invites(person["id"], hash_password(password))
    _sign_in(request, person["id"])
    return RedirectResponse("/", status_code=303)


def not_signed_in(request: Request, _exc: NotSignedIn):
    """Exception handler: sign-in page for pages, 401 for the API."""
    if request.url.path.startswith("/api/"):
        return JSONResponse({"ok": False, "error": "signed out",
                             "hint": "You are signed out. Reload the page."}, status_code=401)
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return RedirectResponse(f"/login?next={quote(target)}", status_code=303)


def can_create(store, user) -> bool:
    """Site admins, and anyone who is admin on a course, create courses."""
    return bool(user["site_admin"]) or "admin" in store.roles(user["id"]).values()


def tidy_name(name: str) -> str:
    """A person's name as typed, with each all-lowercase part capitalised: "tor ta" ->
    "Tor Ta", "anne-marie berg" -> "Anne-Marie Berg"; a part with a capital ("McDonald")
    stays as typed."""
    def part(p: str) -> str:
        return p[:1].upper() + p[1:] if p.islower() else p
    return " ".join("-".join(part(p) for p in word.split("-")) for word in name.split())
