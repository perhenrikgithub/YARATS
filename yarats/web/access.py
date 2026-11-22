"""The access code: open the link printed at startup (…/?t=<code>) once and a
cookie keeps that browser signed in for a week. Static files need no code."""
from __future__ import annotations

import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

COOKIE = "yarats_access"
WEEK = 7 * 24 * 3600


def require_access(app: FastAPI, token: str, templates: Jinja2Templates) -> None:
    @app.middleware("http")
    async def check(request: Request, call_next):
        if request.url.path.startswith("/static/") or request.url.path == "/favicon.ico":
            return await call_next(request)
        given = request.query_params.get("t")
        if given is not None and secrets.compare_digest(given, token):
            resp = RedirectResponse(str(request.url.remove_query_params("t")), status_code=303)
            resp.set_cookie(COOKIE, token, max_age=WEEK, httponly=True, samesite="lax")
            return resp
        if not secrets.compare_digest(request.cookies.get(COOKIE, ""), token):
            if request.url.path.startswith("/api/"):
                return JSONResponse({"ok": False, "error": "no access"}, status_code=401)
            return HTMLResponse(templates.get_template("locked.html").render(), status_code=401)
        return await call_next(request)
