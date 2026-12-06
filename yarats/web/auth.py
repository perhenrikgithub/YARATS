"""Accounts, sign-in and who may do what.

People sign in with e-mail and password (argon2 hashes). A signed session cookie
keeps them signed in for SESSION_HOURS from signing in (not from the last click). The
cookie also holds the user's session generation (users.session_gen): signing out, or
setting a new password, moves it on, which ends every session of that user, on every
device, a stolen cookie's too. Nobody types a password for someone else:
adding a person (or resetting their password) makes a one-time link, valid for
INVITE_DAYS, that the admin passes on; the person sets their own password there.

Roles are per course (course_staff): "admin" (course responsible: adds staff and
RATs, closes RATs) or "ta" (uploads, reviews). A site admin may create courses and
counts as admin on every course. Someone outside a course gets 404 for its pages,
so they can't tell what exists.

Every POST carries the session's CSRF token, as a form field "csrf" (forms) or the
header X-CSRF-Token (desk.js), and SameSite=Lax cookies add a second guard. A GET
that notes something (a download, a sheet held open) notes it only when the browser
says the request came from this site or was typed (same_origin).

Sign-in is open to the internet, and an argon2 check takes 64 MiB: at most HASHING
checks run at once (more wait their turn, without taking a thread; past WAITING, the
answer is 429), and every attempt is counted before its check, so a burst from one
address can't slip past the throttles.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import anyio
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from .store import Row, Store

SESSION_HOURS = 12
INVITE_DAYS = 7
MIN_PASSWORD = 10
SAFE = {"GET", "HEAD", "OPTIONS"}
ROLES = ("admin", "ta")
HASHING = 4                 # argon2 checks at once (64 MiB each)
WAITING = 64                # sign-ins waiting for one; more get 429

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
    """The signed-in user, or None: no session, a session older than SESSION_HOURS, or
    one from before the user signed out or set a new password (session_gen)."""
    uid = request.session.get("uid")
    if uid is None:
        return None
    if time.time() - request.session.get("at", 0) > SESSION_HOURS * 3600:
        return None
    user = store_of(request).user(uid)
    if user is None or not user["active"] or not user["password_hash"]:
        return None
    if request.session.get("gen") != user["session_gen"]:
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


def same_origin(request: Request) -> bool:
    """False for a request another site started (a link or an image elsewhere), by the
    browser's Sec-Fetch-Site; a GET that notes something (a download, a sheet held)
    notes it only when this is True. Browsers that don't send the header pass."""
    return request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none")


def template_context(request: Request) -> dict:
    """For every template: the signed-in user, their role per course, and the CSRF token."""
    user = current_user(request)
    return {"user": user, "user_roles": store_of(request).roles(user["id"]) if user else {},
            "csrf": csrf_token(request)}


# ---- failed sign-ins -----------------------------------------------------------------
class Throttle:
    """At most `limit` failures per key within `window` seconds. Keys with nothing left
    in the window are forgotten, so made-up keys don't pile up in memory."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._failures: dict[str, deque] = defaultdict(deque)
        self._swept = time.monotonic()

    def blocked(self, key: str) -> bool:
        self._sweep()
        q = self._failures.get(key)
        if not q:
            return False
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return len(q) >= self.limit

    def fail(self, key: str) -> None:
        self._failures[key].append(time.monotonic())

    def undo(self, key: str) -> None:
        """Take back the last fail() (an attempt counted before it was checked, that succeeded)."""
        q = self._failures.get(key)
        if q:
            q.pop()

    def _sweep(self) -> None:
        now = time.monotonic()
        if now - self._swept < self.window:
            return
        self._swept = now
        for key in [k for k, q in self._failures.items() if not q or q[-1] < now - self.window]:
            del self._failures[key]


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


_hashing: anyio.Semaphore | None = None          # made on first use, in the server's event loop
_waiting = 0


def _sign_in_check(store: Store, email: str, password: str) -> Row | None:
    user = store.user_by_email(email)
    return user if check_password(user, password) else None


@router.post("/login", response_class=HTMLResponse)
async def login(request: Request, email: str = Form(""), password: str = Form(""), next: str = Form("/")):
    """Async, so that sign-ins waiting for an argon2 check hold no thread (HASHING)."""
    global _hashing, _waiting
    address = request.client.host if request.client else "?"
    key = email.strip().lower()
    if BY_EMAIL.blocked(key) or BY_ADDRESS.blocked(address) or _waiting >= WAITING:
        return _page(request, "login.html", 429, next=_safe_next(next), email=email,
                     error="Too many attempts. Wait a quarter of an hour and try again.")
    BY_EMAIL.fail(key)                             # counted now; taken back if it succeeds
    BY_ADDRESS.fail(address)
    if _hashing is None:
        _hashing = anyio.Semaphore(HASHING)
    _waiting += 1
    try:
        async with _hashing:
            user = await run_in_threadpool(_sign_in_check, store_of(request), email, password)
    finally:
        _waiting -= 1
    if user is None:
        return _page(request, "login.html", 401, next=_safe_next(next), email=email,
                     error="Wrong e-mail or password.")
    BY_EMAIL.undo(key)
    BY_ADDRESS.undo(address)
    _sign_in(request, user)
    return RedirectResponse(_safe_next(next), status_code=303)


def _sign_in(request: Request, user: Row) -> None:
    request.session.clear()                       # a new session, with a new CSRF token
    request.session.update(uid=user["id"], gen=user["session_gen"], at=int(time.time()))
    csrf_token(request)


@router.post("/logout")
def logout(request: Request):
    """Signs out everywhere: every session of the user ends (session_gen)."""
    user = current_user(request)
    if user is not None:
        store_of(request).end_sessions(user["id"])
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
    store.use_invites(person["id"], hash_password(password))       # ends their other sessions
    _sign_in(request, store.user(person["id"]))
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
