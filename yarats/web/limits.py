"""How much one person can make the site take in: the size of a request, the space left on
the disk. (Limits on what is inside a file are beside the code that reads it: MAX_PAGES in
uploads.py, MAX_TEXT_FILE in mdfiles.py, MAX_STUDENTS in ratfile.py, MAX_TEX in builds.py.)

A form with files is written to the disk (TMPDIR) while it arrives, before any route runs,
so BodyLimit stops it by its size first: ANONYMOUS for someone not signed in (they only
have the sign-in form, a password link and the scratchcard), else by the path. Caddy has the
same limits by path (deploy/Caddyfile): change them together.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .auth import current_user

MB = 1000 * 1000
ANONYMOUS = 64 * 1000
OTHER = 10 * MB                       # the editor's JSON, an image, a roster
PATHS = [(re.compile(r"/courses/[^/]+/uploads"), 1000 * MB),                    # scans, several PDFs
         (re.compile(r"/courses/[^/]+/rats/import|/rats/[^/]+/import"), 65 * MB)]   # mdfiles.MAX_UPLOAD
MIN_FREE = 1000 * MB                  # with less left on the disk, no more files are taken


def body_limit(path: str, signed_in: bool) -> int:
    """The largest request body, in bytes, for a path."""
    if not signed_in:
        return ANONYMOUS
    return next((size for pattern, size in PATHS if pattern.fullmatch(path)), OTHER)


def message(limit: int) -> str:
    size = f"{limit // MB} MB" if limit >= MB else f"{limit // 1000} KB"
    return f"What was sent is larger than {size}, the most that is taken here"


def disk_full(folder: Path) -> str:
    """Why no more files are taken (the database needs the space left), or ""."""
    if shutil.disk_usage(folder).free >= MIN_FREE:
        return ""
    return "The server's disk is almost full, so no files are taken now. Tell whoever runs the site"


class BodyLimit:
    """Refuses a request whose body is over body_limit: at once if it says its size
    (Content-Length), else as soon as more than that has arrived. `refuse(request, limit)`
    makes the answer."""

    def __init__(self, app, refuse):
        self.app, self.refuse = app, refuse

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        request = Request(scope)
        length = request.headers.get("content-length", "")
        size = int(length) if length.isascii() and length.isdigit() else None
        if size is not None and size <= ANONYMOUS:
            return await self.app(scope, receive, send)       # the server holds it to that size
        signed_in = await run_in_threadpool(current_user, request) is not None
        limit = body_limit(scope["path"], signed_in)
        if size is not None and size > limit:
            response = await self.refuse(request, limit)
            return await response(scope, receive, send)
        got = 0

        async def counted():
            nonlocal got
            part = await receive()
            got += len(part.get("body", b""))
            if got > limit:
                raise HTTPException(413, message(limit))
            return part

        await self.app(scope, counted, send)
