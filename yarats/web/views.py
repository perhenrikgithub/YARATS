"""Helpers the routers share for answering with a page: render a template, redirect
after a form (with a message for the next page: flash), a CSV download, the home page
(also shown again with an error by the course form). Routers import these and the
services, never each other."""
from __future__ import annotations

import csv
import io
import os
import re

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .auth import can_create, require_user
from .backup import site_status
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


def flash(request: Request, message: str) -> None:
    """A message for the next page this session shows (taken with take_flash). Kept in
    the session, not the address, so a link from elsewhere can't put words on a page."""
    request.session["flash"] = message


def take_flash(request: Request) -> str:
    return request.session.pop("flash", "")


_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_FORMULA = ("=", "+", "-", "@", "\t", "\r")      # what a spreadsheet may take as a formula


def csv_cell(value):
    """A cell as a spreadsheet will read it as text: text starting with = + - @ or a tab
    or carriage return gets a leading ' so that Excel or Sheets don't run it as a
    formula (a student called "=HYPERLINK(...)"). Numbers stay as they are."""
    if isinstance(value, str) and value[:1] in _FORMULA and not _NUMBER.fullmatch(value):
        return "'" + value
    return value


def csv_download(rows, filename: str) -> Response:
    """Rows (the first is the header) as a CSV file to download; every cell through csv_cell."""
    buf = io.StringIO()
    w = csv.writer(buf)
    for row in rows:
        w.writerow([csv_cell(v) for v in row])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def home_page(request: Request, status: int = 200, **values) -> HTMLResponse:
    """The home page: a card per course with what is left to do in its RATs, and
    (site admins and course admins) the form for creating a course, open when `values` has `form`;
    site admins also get a card with the site's status (backup.site_status)."""
    c = ctx(request)
    user = require_user(request)
    roles = c.store.roles(user["id"])
    courses = [co for co in c.store.courses() if user["site_admin"] or co["id"] in roles]
    cards = [c.courses.card(co) for co in courses]
    site = site_status(c.data, c.store) if user["site_admin"] else None
    return c.templates.TemplateResponse(request, "home.html", {
        "cards": [k for k in cards if not k["course"]["archived_at"]],
        "archived": [k for k in cards if k["course"]["archived_at"]], "roles": roles, "active": "courses",
        "site": site, "icons": ICONS, "default_icon": DEFAULT_ICON,
        "can_create": can_create(c.store, user), "form": None, "error": "", "note": "", "link": "",
        **values}, status_code=status)
