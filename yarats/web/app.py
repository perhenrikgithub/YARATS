"""FastAPI app: upload scanned iRAT sheets (PDF), review what the reader flagged.

    access.py   the access code (link with ?t=<code>, then a cookie)
    pages.py    HTML pages (start, uploads, a RAT's sheets, review, how to scan), CSV, images
    api.py      JSON API for desk.js
    rats.py     the course's RATs with their answer keys and sheet states
    uploads.py  uploaded PDFs, read page by page in the background
    sheets.py   each sheet's state (status, section, rows, score)
    status.py   statuses and sections
    store.py    reads and writes; db.py: the tables and migrations
    media.py    scan images on disk
"""
from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import api, pages
from .access import require_access
from .context import Context
from .media import Media
from .rats import Rats
from .store import Store
from .uploads import Uploads

HERE = Path(__file__).resolve().parent


def create_app(data_dir: str | Path, token: str | None = None, rat_path: str | Path | None = None,
               key_path: str | Path | None = None) -> FastAPI:
    """The site on a data folder (database, uploads, images). With a RAT file and the
    answer key of its printed sheets, that RAT is added if it isn't there yet."""
    data = Path(data_dir)
    store = Store(data / "yarats.db")
    media = Media(data / "scans")
    rats = Rats(store, media, data / "uploads")
    if rat_path and key_path:
        rats.import_files(rat_path, key_path)
    uploads = Uploads(rats, store, media, data / "uploads")
    templates = Jinja2Templates(directory=HERE / "templates")
    token = token or secrets.token_urlsafe(9)

    app = FastAPI(title="YARATS", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.yarats = Context(store, media, rats, uploads, templates)
    app.state.token = token
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    require_access(app, token, templates)
    app.include_router(pages.router)
    app.include_router(api.router)
    return app
