"""FastAPI app: scan iRAT sheets from a phone, review flagged rows, see scores.

Every page and API call needs the access code: open the link printed at startup
(…/?t=<code>) once and a cookie keeps you signed in on that phone.
"""
from __future__ import annotations

import csv
import io
import json
import re
import secrets
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..grading import LETTERS, grade_sheet
from ..layout import load_layout
from ..omr_prototype import REASONS, ScanError, block_overlay, read_photo, review_reason, row_crop
from ..ratfile import load_rat
from ..sheet_ids import display, is_valid, normalise
from .store import Store

HERE = Path(__file__).resolve().parent
COOKIE = "yarats_access"
MEDIA_NAME = re.compile(r"^[0-9A-Z]{9}-[0-9a-f]{8}(_overlay|_row\d{1,2})?\.jpg$")
MAX_UPLOAD = 25 * 1024 * 1024


class AnswerIn(BaseModel):
    position: int
    value: str          # "A".."E" or "blank"


def create_app(rat_path: str | Path, key_path: str | Path, data_dir: str | Path,
               token: str | None = None) -> FastAPI:
    rat = load_rat(rat_path)
    key = json.loads(Path(key_path).read_text(encoding="utf-8"))
    if key["rat_id"] != rat.id:
        raise SystemExit(f"key is for RAT {key['rat_id']!r}, RAT file is {rat.id!r}")
    sheets = {s["sheet_id"]: s for s in key["sheets"]}
    layout = key.get("layout", "v1")               # what the sheets were printed with
    load_layout(layout)                            # unknown layout: fail at startup
    data = Path(data_dir)
    media = data / "scans"
    media.mkdir(parents=True, exist_ok=True)
    store = Store(data / "yarats.db")
    token = token or secrets.token_urlsafe(9)

    def delete_images(sid: str) -> None:
        """Photos are only kept while a sheet is being reviewed: once the TA
        confirms it, every image of that sheet goes (also from replaced scans)."""
        for f in media.glob(f"{sid}-*.jpg"):
            f.unlink(missing_ok=True)
        store.forget_images(sid)

    for sid in store.confirmed_sheets():           # left over from earlier versions
        delete_images(sid)

    app = FastAPI(title="YARATS scanner", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token, app.state.store, app.state.rat = token, store, rat
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    # ---- access code ---------------------------------------------------------
    @app.middleware("http")
    async def require_access(request: Request, call_next):
        if request.url.path.startswith("/static/") or request.url.path == "/favicon.ico":
            return await call_next(request)
        given = request.query_params.get("t")
        if given is not None and secrets.compare_digest(given, token):
            clean = request.url.remove_query_params("t")
            resp = RedirectResponse(str(clean), status_code=303)
            resp.set_cookie(COOKIE, token, max_age=7 * 24 * 3600, httponly=True, samesite="lax")
            return resp
        if not secrets.compare_digest(request.cookies.get(COOKIE, ""), token):
            if request.url.path.startswith("/api/"):
                return JSONResponse({"ok": False, "error": "no access"}, status_code=401)
            return HTMLResponse(templates.get_template("locked.html").render(), status_code=401)
        return await call_next(request)

    # ---- helpers -------------------------------------------------------------
    def counts_for(sid: str) -> list[int] | None:
        s = sheets.get(sid)
        return [len(q["options"]) for q in s["questions"]] if s else None

    def sheet_state(sid: str) -> dict:
        s = sheets[sid]
        stored = store.answers(sid)
        scan = store.latest_scan(sid)
        answers = {p: r["final"] for p, r in stored.items()}
        grade = grade_sheet(rat, s, answers)
        rows = []
        for q, g in zip(s["questions"], grade.rows):
            r = stored.get(q["position"])
            prefix = scan["image"] if scan else None
            reason = (r["reason"] or review_reason(r["states"])) if r and r["auto"] == "review" else ""
            rows.append({
                "position": q["position"],
                "options": LETTERS[:len(q["options"])],
                "states": r["states"] if r else None,
                "auto": r["auto"] if r else None,
                "final": r["final"] if r else None,
                "source": r["source"] if r else None,
                "reason": reason,
                "reason_text": REASONS.get(reason, ""),
                "correct": g.correct,
                "crop": f"/media/{prefix}_row{q['position']}.jpg" if prefix and r and r["states"] else None,
            })
        needs_confirm = bool(scan and not scan["confirmed"])     # every scan is confirmed by a TA
        if not stored:
            status = "not_scanned"
        elif grade.pending:
            status = "needs_ta"         # flagged rows: a TA has to judge them
        elif needs_confirm:
            status = "to_confirm"       # read cleanly, waiting for the Confirm tap
        else:
            status = "done"
        st = s["student"]
        return {
            "ok": True, "sheet_id": sid, "sheet_id_display": display(sid),
            "student": st, "status": status,
            "points": grade.points, "max_points": grade.max_points, "pending": grade.pending,
            "needs_confirm": needs_confirm,
            "scanned_at": scan["created"] if scan else None,
            "overlay": f"/media/{scan['image']}_overlay.jpg" if scan and scan["image"] else None,
            "rows": rows,
        }

    def progress() -> dict:
        states = [sheet_state(sid)["status"] for sid in sheets]
        return {"expected": len(states),
                "scanned": sum(s != "not_scanned" for s in states),
                "needs_ta": states.count("needs_ta"),
                "to_confirm": states.count("to_confirm"),
                "done": states.count("done"),
                "missing": states.count("not_scanned")}

    def page(request: Request, name: str, **ctx):
        return templates.TemplateResponse(request, name, {"rat": rat, "course": rat.course, **ctx})

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    # ---- pages -----------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        rows = [sheet_state(sid) for sid in sheets]
        order = {"needs_ta": 0, "to_confirm": 1, "not_scanned": 2, "done": 3}
        rows.sort(key=lambda r: (order[r["status"]], int(r["student"]["team"] or 0)
                                 if str(r["student"]["team"] or "0").isdigit() else 0,
                                 r["student"]["name"]))
        return page(request, "index.html", sheets=rows, progress=progress())

    @app.get("/scan", response_class=HTMLResponse)
    def scan_page(request: Request):
        return page(request, "scan.html", progress=progress())

    @app.get("/sheet/{sid}", response_class=HTMLResponse)
    def sheet_page(request: Request, sid: str):
        sid = normalise(sid)
        if sid not in sheets:
            raise HTTPException(404, "Unknown sheet")
        return page(request, "sheet.html", sid=sid, state=sheet_state(sid),
                    changes=store.changes(sid))

    @app.get("/manual", response_class=HTMLResponse)
    def manual_page(request: Request, q: str = ""):
        error = None
        if q:
            sid = normalise(q)
            if is_valid(sid) and sid in sheets:
                return RedirectResponse(f"/sheet/{sid}", status_code=303)
            error = ("That isn't a valid sheet ID. Check the characters printed under the QR code "
                     "(beside it on older sheets)." if not is_valid(sid)
                     else "That sheet ID isn't part of this RAT.")
        missing = [sheet_state(sid) for sid in sheets if not store.has_answers(sid)]
        missing.sort(key=lambda r: r["student"]["name"])
        return page(request, "manual.html", missing=missing, error=error, q=q)

    @app.get("/export.csv")
    def export_csv():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["student_id", "name", "student_no", "team", "sheet_id", "status",
                    "irat_points", "irat_max", "pending_rows"])
        for sid in sheets:
            s = sheet_state(sid)
            st = s["student"]
            scanned = s["status"] != "not_scanned"
            w.writerow([st["id"], st["name"], st["student_no"], st["team"], s["sheet_id_display"],
                        s["status"], s["points"] if scanned else "", s["max_points"],
                        " ".join(map(str, s["pending"])) if scanned else ""])
        return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{rat.id}_irat.csv"'})

    @app.get("/media/{name}")
    def media_file(name: str):
        if not MEDIA_NAME.match(name) or not (media / name).is_file():
            raise HTTPException(404)
        return FileResponse(media / name, media_type="image/jpeg",
                            headers={"Cache-Control": "private, max-age=3600"})

    # ---- API ---------------------------------------------------------------------
    @app.get("/api/progress")
    def api_progress():
        return progress()

    @app.get("/api/sheet/{sid}")
    def api_sheet(sid: str):
        sid = normalise(sid)
        if sid not in sheets:
            raise HTTPException(404, "Unknown sheet")
        return sheet_state(sid)

    @app.post("/api/scan")
    def api_scan(photo: UploadFile = File(...), replace: bool = Form(False),
                 sheet_id: str | None = Form(None)):
        raw = photo.file.read(MAX_UPLOAD + 1)
        if len(raw) > MAX_UPLOAD:
            return {"ok": False, "error": "photo too large", "hint": "Photos up to 25 MB."}
        gray = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return {"ok": False, "error": "not an image",
                    "hint": "The photo couldn't be opened. Try again with the camera."}
        if sheet_id:
            sheet_id = normalise(sheet_id)
            if not is_valid(sheet_id):
                return {"ok": False, "error": "invalid sheet id",
                        "hint": "That sheet ID isn't valid. Check the characters under the QR code.",
                        "ask_sheet_id": True}
        try:
            read = read_photo(gray, counts_for, sheet_id, layout)
        except ScanError as e:
            return {"ok": False, "error": str(e), "hint": e.hint,
                    "ask_sheet_id": "QR" in str(e)}
        sid = read.sheet_id
        if store.has_answers(sid) and not replace:
            st = sheet_state(sid)
            return {"ok": False, "duplicate": True, "sheet_id": sid,
                    "student": st["student"], "status": st["status"],
                    "error": "already scanned",
                    "hint": f"{st['student']['name']}'s sheet is already in. Replace it with this photo?"}
        prefix = f"{sid}-{uuid4().hex[:8]}"
        (media / f"{prefix}.jpg").write_bytes(raw)
        counts = counts_for(sid)
        cv2.imwrite(str(media / f"{prefix}_overlay.jpg"), block_overlay(read, counts),
                    [cv2.IMWRITE_JPEG_QUALITY, 80])
        for row in read.rows:
            cv2.imwrite(str(media / f"{prefix}_row{row.position}.jpg"), row_crop(read, row.position),
                        [cv2.IMWRITE_JPEG_QUALITY, 85])
        store.save_scan(sid, prefix, read.markers_found,
                        [(r.position, r.states, r.result, r.reason) for r in read.rows])
        return {**sheet_state(sid), "replaced": replace, "progress": progress()}

    @app.post("/api/sheet/{sid}/answer")
    def api_answer(sid: str, body: AnswerIn):
        sid = normalise(sid)
        if sid not in sheets:
            raise HTTPException(404, "Unknown sheet")
        n = len(sheets[sid]["questions"])
        if not 1 <= body.position <= n:
            raise HTTPException(422, "No such question on this sheet")
        allowed = set(LETTERS[:len(sheets[sid]["questions"][body.position - 1]["options"])]) | {"blank"}
        if body.value not in allowed:
            raise HTTPException(422, f"Answer must be one of {sorted(allowed)}")
        store.set_answer(sid, body.position, body.value,
                         "ta" if store.latest_scan(sid) else "manual")
        return sheet_state(sid)

    @app.post("/api/sheet/{sid}/confirm")
    def api_confirm(sid: str):
        sid = normalise(sid)
        if sid not in sheets:
            raise HTTPException(404, "Unknown sheet")
        pending = sheet_state(sid)["pending"]
        if pending:
            qs = ", ".join(map(str, pending))
            return {"ok": False, "error": "rows still open", "pending": pending,
                    "hint": f"Choose an answer for question{'s' if len(pending) > 1 else ''} {qs} first."}
        store.confirm(sid)
        delete_images(sid)
        return {**sheet_state(sid), "progress": progress()}

    @app.post("/api/sheet/{sid}/discard")
    def api_discard(sid: str):
        """Retake photo: drop the scan that is waiting for confirmation, so the sheet
        is not scanned again. A confirmed sheet is replaced by scanning it instead."""
        sid = normalise(sid)
        if sid not in sheets:
            raise HTTPException(404, "Unknown sheet")
        scan = store.latest_scan(sid)
        if not scan or scan["confirmed"]:
            return {"ok": False, "error": "nothing to retake",
                    "hint": "This sheet has no unconfirmed scan. Scan it again to replace it."}
        store.discard_scan(sid)
        delete_images(sid)
        return {**sheet_state(sid), "progress": progress()}

    return app
