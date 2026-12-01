"""Helpers the routers share for answering with a page: render a template, redirect
after a form, the home page (also shown again with an error by the course form).
Routers import these and the services, never each other."""
from __future__ import annotations

import os

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .auth import can_create, require_user
from .context import Context, ctx
from .courses import DEFAULT_ICON, ICONS


def page(request: Request, c: Context, name: str, status: int = 200, **values) -> HTMLResponse:
    return c.templates.TemplateResponse(request, name, values, status_code=status)


def public_url(request: Request) -> str:
    """Where the students' phones reach the site (the team sheets' QR codes):
    YARATS_PUBLIC_URL, or else the address of this request."""
    return os.environ.get("YARATS_PUBLIC_URL") or str(request.base_url).rstrip("/")


def back(url: str) -> RedirectResponse:
    """After a form: go to `url` (303, so a reload doesn't post again)."""
    return RedirectResponse(url, status_code=303)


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
