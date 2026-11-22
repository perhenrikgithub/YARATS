"""FastAPI app: upload scanned PDFs or scan with a phone, review flagged sheets.

    access.py   the access code (link with ?t=<code>, then a cookie)
    pages.py    HTML pages (start, uploads, sheets, review, phone pages), CSV, images
    api.py      JSON API for app.js and desk.js
    uploads.py  uploaded PDFs, read page by page in the background
    sheets.py   each sheet's state (status, rows, pending, score)
    status.py   statuses with their labels
    store.py    SQLite: scans, answers, change log
    media.py    scan images on disk
"""
from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..key import AnswerKey
from ..layout import load_layout
from ..ratfile import load_rat
from . import api, pages
from .access import require_access
from .context import Context
from .media import Media
from .sheets import Sheets
from .store import Store
from .uploads import Uploads

HERE = Path(__file__).resolve().parent


def create_app(rat_path: str | Path, key_path: str | Path, data_dir: str | Path,
               token: str | None = None) -> FastAPI:
    rat = load_rat(rat_path)
    key = AnswerKey.load(key_path)
    if key.rat_id != rat.id:
        raise SystemExit(f"key is for RAT {key.rat_id!r}, RAT file is {rat.id!r}")
    load_layout(key.layout)                        # unknown layout: fail at startup
    data = Path(data_dir)
    store = Store(data / "yarats.db")
    media = Media(data / "scans")
    sheets = Sheets(rat, key, store, media)
    sheets.drop_confirmed_images()
    templates = Jinja2Templates(directory=HERE / "templates")
    token = token or secrets.token_urlsafe(9)

    app = FastAPI(title="YARATS scanner", docs_url=None, redoc_url=None, openapi_url=None)
    uploads = Uploads(sheets, store, media, data / "uploads", key.layout)
    app.state.yarats = Context(rat, key.layout, store, media, sheets, templates, uploads)
    app.state.token, app.state.store, app.state.rat = token, store, rat
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    require_access(app, token, templates)
    app.include_router(pages.router)
    app.include_router(api.router)
    return app
