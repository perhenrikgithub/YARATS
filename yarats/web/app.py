"""FastAPI app: course staff upload scanned iRAT sheets (PDF) and review what the
reader flagged; course admins add staff and RATs.

    auth.py     accounts, sign-in, roles per course, CSRF, password links
    pages.py    courses, uploads, a RAT's sheets, review, how to scan, CSV, images
    admin.py    staff, students and sheets of a course; courses (site admins)
    editor.py   writing a RAT: new drafts, the editor, saving
    mdfiles.py  RATs as Markdown files: import and export
    scores.py   a course's scores, all RATs in one table and one CSV
    api.py      JSON API for desk.js
    rats.py     the RATs with their answer keys and sheet states
    uploads.py  uploaded PDFs, read page by page in the background
    builds.py   a RAT's sheets built with pdflatex in the background
    courses.py  course icons, deleting a course (after a day), the home page's cards
    sheets.py   each sheet's state (status, section, rows, score)
    status.py   statuses and sections
    store.py    reads and writes; db.py: the tables and migrations
    media.py    scan images on disk
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import admin, api, auth, editor, mdfiles, pages, scores
from .builds import Builds
from .context import Context
from .courses import Courses, local_time
from .media import Media
from .rats import Rats
from .store import Store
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
    app.state.yarats = Context(store, media, rats, uploads, builds, courses, templates, data)
    app.add_middleware(SessionMiddleware, secret_key=secret_key(data), session_cookie="yarats_session",
                       max_age=auth.SESSION_HOURS * 3600, same_site="lax", https_only=https)
    app.add_exception_handler(auth.NotSignedIn, auth.not_signed_in)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    for r in (auth.router, pages.router, admin.router, editor.router, mdfiles.router, scores.router,
              api.router):
        app.include_router(r)
    return app
