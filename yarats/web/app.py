"""FastAPI app: course staff upload scanned iRAT sheets (PDF) and review what the
reader flagged; course admins add staff and RATs.

Routes (each imports services and views.py, never another router):
    auth.py     accounts, sign-in, roles per course, CSRF, password links
    pages.py    courses, uploads, a RAT's sheets, review, how to scan, CSV, images
    admin.py    staff, students and sheets of a course; courses (site admins)
    editor.py   writing a RAT: new drafts, the editor, saving
    mdfiles.py  RATs as Markdown files: import and export
    scores.py   a course's scores, all RATs in one table and one CSV
    statpages.py  a RAT's question results: how the class answered, and exports for the class
    api.py      JSON API for desk.js
    tratpages.py  the tRAT for the staff: team sheets, open and close, live view, fixes
    scratch.py  the scratchcard on a team's phone (/t: no account, the team's link)
    views.py    rendering a page, redirecting after a form, the home page
Services:
    ratdoc.py   a RAT's document: the editor's shape, problems, copies, scoring changes
    results.py  a course's scores across its RATs
    stats.py    a RAT's question results (live, or kept when its course was archived)
    trat.py     the tRAT: team cards, scratches, each student's tRAT score
    rats.py     the RATs with their answer keys and sheet states
    uploads.py  uploaded PDFs, read page by page in the background
    builds.py   a RAT's sheets built with pdflatex in the background
    courses.py  course icons, deleting a course (after a day), the home page's cards
    sheets.py   each sheet's state (status, section, rows, score)
    status.py   statuses and sections
    store.py    reads and writes, the audit log; db.py: the tables and migrations
    media.py    scan images on disk
    limits.py   how large a request may be, how full the disk

A refused request (HTTPException, a form that doesn't validate) is an error page for
the browser and JSON for scripts and the API (http_error, validation_error).
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import admin, api, auth, editor, limits, mdfiles, pages, scores, scratch, statpages, tratpages
from .builds import Builds
from .context import Context
from .courses import Courses, local_time
from .media import Media
from .rats import Rats
from .store import Store
from .trat import Trat
from .uploads import Uploads

HERE = Path(__file__).resolve().parent


def static_url(path: str) -> str:
    """/static/<path>?v=<when the file last changed>: a browser fetches a changed
    stylesheet or script again instead of using the copy it has cached."""
    try:
        version = int((HERE / "static" / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


def secret_key(data: Path) -> str:
    """Signs the session cookies; kept in the data folder so sign-ins survive a restart."""
    f = data / "secret_key"
    if not f.exists():
        data.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_urlsafe(48))
        f.chmod(0o600)
    return f.read_text().strip()


ERRORS = {        # status -> heading, icon on the error page
    400: ("That didn't work", "circle-exclamation"), 403: ("Not allowed", "lock"),
    404: ("Not found", "circle-question"), 409: ("That can't be done now", "triangle-exclamation"),
    413: ("Too large", "triangle-exclamation"), 422: ("Check what you entered", "triangle-exclamation"),
}


def wants_page(request: Request) -> bool:
    """A browser opening a page or posting a form (it asks for HTML), not desk.js or
    editor.js (fetch asks for anything) and not the API."""
    return "text/html" in request.headers.get("accept", "") and not request.url.path.startswith("/api/")


def error_page(request: Request, status: int, message: str):
    heading, icon = ERRORS.get(status, ("Something went wrong", "circle-exclamation"))
    return request.app.state.yarats.templates.TemplateResponse(
        request, "error.html", {"status": status, "heading": heading, "icon": icon, "message": message},
        status_code=status)


async def http_error(request: Request, exc: StarletteHTTPException):
    """A refused request: a page for the browser, JSON ({"detail"}) for scripts."""
    if not wants_page(request):
        return await http_exception_handler(request, exc)
    message = exc.detail if isinstance(exc.detail, str) and exc.detail.lower() != "not found" else ""
    return error_page(request, exc.status_code, message or {
        404: "There is nothing here, or it isn't on a course you work on."}.get(exc.status_code, ""))


async def too_large(request: Request, limit: int):
    """A request body over its limit (limits.BodyLimit), refused before it is read."""
    return await http_error(request, StarletteHTTPException(413, limits.message(limit)))


async def validation_error(request: Request, exc: RequestValidationError):
    """A form or request with a field missing or of the wrong kind."""
    if not wants_page(request):
        return await request_validation_exception_handler(request, exc)
    fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
    return error_page(request, 422, "Something in the form was missing or not valid"
                      + (f" ({', '.join(fields)})." if fields else "."))


class FreshPages:
    """Pages (HTML) are never kept by the browser (Cache-Control: no-store), so the
    back button shows a page as it is now: a draft made a moment ago is in the list.
    A page costs a few milliseconds to make again; static files are cached as before."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_fresh(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if headers.get("content-type", "").startswith("text/html") and "cache-control" not in headers:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_fresh)


def create_app(data_dir: str | Path, rat_path: str | Path | None = None, key_path: str | Path | None = None,
               https: bool | None = None) -> FastAPI:
    """The site on a data folder (database, uploads, images). With a RAT file and the
    answer key of its printed sheets, that RAT is added (to the course its file
    names) if it isn't there yet. `https` (default: environment YARATS_HTTPS=1) marks
    the session cookie Secure."""
    data = Path(data_dir)
    store = Store(data / "yarats.db")
    media = Media(data / "scans")
    rats = Rats(store, media, data / "uploads")
    if rat_path and key_path:
        rats.import_files(rat_path, key_path)
    uploads = Uploads(rats, store, media, data / "uploads")
    builds = Builds(rats, store, data / "builds")
    courses = Courses(store, rats, media, data / "uploads", data / "builds")
    courses.start_timer()                          # courses whose deletion time has come
    templates = Jinja2Templates(directory=HERE / "templates", context_processors=[auth.template_context])
    templates.env.filters["localtime"] = local_time
    templates.env.globals["static"] = static_url
    if https is None:
        https = os.environ.get("YARATS_HTTPS") == "1"

    app = FastAPI(title="YARATS", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.yarats = Context(store, media, rats, uploads, builds, courses, Trat(store), templates, data)
    app.state.secret_key, app.state.https = secret_key(data), https
    app.add_middleware(limits.BodyLimit, refuse=too_large)      # innermost: it needs the session
    app.add_middleware(FreshPages)
    app.add_middleware(SessionMiddleware, secret_key=app.state.secret_key, session_cookie="yarats_session",
                       max_age=auth.SESSION_HOURS * 3600, same_site="lax", https_only=https)
    app.add_exception_handler(auth.NotSignedIn, auth.not_signed_in)
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    # The phones' routes first: in class they are most of the requests, and the routes are
    # tried in this order (matching ~80 staff routes first cost a poll about a tenth of its time).
    for r in (scratch.router, auth.router, pages.router, admin.router, editor.router, mdfiles.router,
              scores.router, statpages.router, api.router, tratpages.router):
        app.include_router(r)
    return app
