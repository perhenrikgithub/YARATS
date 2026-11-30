"""Writing a RAT in the site (docs/rat-editor-plan.md).

    POST /courses/<id>/rats/new   a new draft (the next number, one empty question),
                                  opened in the editor
    GET  /courses/<id>/rats/copy  the RATs that can be copied into the course: those of
                                  every course you are admin on, archived ones too
    POST /courses/<id>/rats/copy  copy one: a draft with the next number, its topic,
                                  questions, options and notes (no date, nothing of
                                  the old course's students)
    GET  /rats/<id>/edit          the editor; read-only for TAs and once sheets are built
    GET  /api/rats/<id>           the RAT as the editor edits it, with its problems
    PUT  /api/rats/<id>           save it (autosave), if nobody saved since its revision
    POST /rats/<id>/preview       build one sample sheet now (LaTeX errors, length);
                                  GET /rats/<id>/preview.pdf is the PDF
    POST /api/rats/<id>/scoring   adjust a question's scoring once the sheets are built
                                  (more options give the point, or it doesn't count),
                                  with a reason; dry_run says what it would change
    POST /rats/<id>/unlock        throw the built sheets away (nothing answered yet) to
                                  add, remove or move questions again
    POST /api/rats/<id>/images    upload an image (PNG or JPG) for a question
    GET  /rats/<id>/images/<name> an image, for the course's staff
    POST /rats/<id>/delete        delete a draft

A RAT stays one `yarats/rat-v1` document in rats.data; the editor works on a
simpler shape (number, topic, date, questions with text, note, options and the
correct one) that is turned into that document on every save. Problems (an empty
text, no correct option, an odd number of $, a number another RAT has) don't stop
saving; they stop *Build sheets*.
"""
from __future__ import annotations

import copy
import json
import re
import secrets
import shutil

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from ..latex_text import unbalanced_dollars
from ..ratfile import FORMAT, MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS, parse_rat
from ..ratmd import DEFAULT_OPTIONS, MAX_TEXT, split_title, title_of
from .auth import csrf_protect, require_user, role_in
from .context import Context, ctx
from .db import now
from .store import Row

router = APIRouter(dependencies=[Depends(csrf_protect)])

ID = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
IMAGE = re.compile(r"^[0-9a-f]{16}\.(png|jpg)$")


# ---- the editor's shape ----------------------------------------------------------
class OptionIn(BaseModel):
    id: str
    text: str = Field("", max_length=MAX_TEXT)


class QuestionIn(BaseModel):
    id: str
    text: str = Field("", max_length=MAX_TEXT)
    note: str = Field("", max_length=MAX_TEXT)
    correct: str | None = None
    options: list[OptionIn]
    image: str | None = None
    history: list[dict] = Field(default_factory=list, max_length=20)   # scoring changed where used before


class RatIn(BaseModel):
    revision: int
    number: int | None = None
    topic: str = Field("", max_length=200)
    date: str = ""
    questions: list[QuestionIn]


def doc_of(row: Row, data: dict) -> dict:
    """The editor's view of a stored RAT."""
    r = data.get("rat", {})
    number, topic = split_title(r.get("title", ""))
    number = row["number"] or r.get("number") or number
    topic = r.get("topic", topic)
    by_id = {q["id"]: q for q in data.get("questions", [])}
    order = (r.get("irat") or {}).get("questions") or list(by_id)
    return {
        "id": row["id"], "revision": row["revision"], "state": row["state"],
        "number": number, "topic": topic, "date": r.get("date") or "",
        "questions": [{"id": q["id"], "text": q.get("stem", ""), "note": q.get("note", ""),
                       "correct": q.get("correct"),
                       "options": [{"id": o["id"], "text": o.get("text", "")} for o in q.get("options", [])],
                       "image": q.get("image"),
                       "image_url": image_url(row["id"], q["image"]) if q.get("image") else None,
                       "accepted": q.get("accepted") or [], "counts": q.get("counts", True),
                       "scoring_reason": q.get("scoring_reason") or "", "history": q.get("history") or []}
                      for q in (by_id[qid] for qid in order if qid in by_id)],
        "copied_from": r.get("copied_from"),
    }


def image_url(rat_id: str, name: str) -> str:
    return f"/rats/{rat_id}/images/{name}"


def apply(data: dict, rat: RatIn, course: Row) -> dict:
    """The stored document with the editor's changes; 422 for a shape no sheet can have."""
    if not 1 <= len(rat.questions) <= MAX_QUESTIONS:
        raise HTTPException(422, f"A RAT has 1 to {MAX_QUESTIONS} questions")
    if rat.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rat.date):
        raise HTTPException(422, "The date must be YYYY-MM-DD")
    seen: set[str] = set()
    questions = []
    before = {q["id"]: q for q in data.get("questions", [])}
    for q in rat.questions:
        ids = [o.id for o in q.options]
        if (not ID.match(q.id) or q.id in seen or not MIN_OPTIONS <= len(ids) <= MAX_OPTIONS
                or len(set(ids)) != len(ids) or not all(ID.match(i) for i in ids)):
            raise HTTPException(422, f"Question {len(questions) + 1}: needs {MIN_OPTIONS} to {MAX_OPTIONS} "
                                "options and ids that are unique")
        if q.image is not None and not IMAGE.match(q.image):
            raise HTTPException(422, f"Question {len(questions) + 1}: not an uploaded image")
        seen.add(q.id)
        kept = {k: v for k, v in before.get(q.id, {}).items()          # the scoring, set elsewhere
                if k in ("accepted", "counts", "scoring_reason", "tags")}
        history = [{k: str(h.get(k) or "")[:300] for k in ("where", "what", "reason")} for h in q.history]
        questions.append({**kept, "id": q.id, "stem": q.text, "note": q.note,
                          **({"history": history} if history else {}),
                          "correct": q.correct if q.correct in ids else None,
                          "options": [{"id": o.id, "text": o.text} for o in q.options],
                          **({"image": q.image} if q.image else {})})
    out = copy.deepcopy(data)
    out["format"] = FORMAT
    out["course"] = {**(out.get("course") or {}),
                     **{f: course[f] for f in ("code", "semester", "name")}}
    r = out.setdefault("rat", {})
    r.update(number=rat.number, topic=rat.topic.strip(), title=title_of(rat.number, rat.topic),
             date=rat.date or None)
    r["irat"] = {**(r.get("irat") or {}), "questions": [q["id"] for q in questions]}
    r.setdefault("trat", {"questions": None, "scoring": "first_attempt"})
    out["questions"] = questions
    return out


def problems(doc: dict, numbers: dict[int, str]) -> list[dict]:
    """What stops *Build sheets*: [{"q": question number or None, "field", "text"}].
    `numbers`: the numbers the course's other RATs have, and their titles."""
    out = []
    n = doc["number"]
    if n and n in numbers:
        out.append({"q": None, "field": "number", "text": f"{numbers[n]} has number {n} already"})
    for i, q in enumerate(doc["questions"], 1):
        if not q["text"].strip():
            out.append({"q": i, "field": "text", "text": "The question has no text"})
        empty = sum(1 for o in q["options"] if not o["text"].strip())
        if empty:
            out.append({"q": i, "field": "options",
                        "text": f"{empty} empty option{'s' if empty != 1 else ''}"})
        if q["correct"] not in {o["id"] for o in q["options"]}:
            out.append({"q": i, "field": "correct", "text": "No correct option marked"})
        if any(unbalanced_dollars(t) for t in [q["text"]] + [o["text"] for o in q["options"]]):
            out.append({"q": i, "field": "text", "text": "An odd number of $: a formula isn't closed"})
    return out


# ---- helpers ------------------------------------------------------------------------
def _other_numbers(c: Context, course_id: str, rat_id: str) -> dict[int, str]:
    out = {}
    for r in c.store.rats(course_id):
        if r["id"] != rat_id:
            n = r["number"] or split_title(r["title"])[0]
            if n:
                out[n] = r["title"]
    return out


def rat_problems(c: Context, rat_id: str) -> list[dict]:
    """A stored RAT's problems (also what *Build sheets* checks)."""
    row = c.store.rat(rat_id)
    return problems(doc_of(row, json.loads(row["data"])), _other_numbers(c, row["course_id"], rat_id))


def _mode(c: Context, request: Request, row: Row) -> tuple[str, str]:
    """How the signed-in user may change this RAT, and if not at all, why:
    "draft" (everything), "fix" (the sheets are built: text, images and the scoring,
    nothing added, removed or moved) or "readonly"."""
    course = c.store.course(row["course_id"])
    if course["archived_at"]:
        return "readonly", "The course is archived."
    if role_in(c.store, require_user(request), row["course_id"]) != "admin":
        return "readonly", "Only the course's admins change its RATs."
    return ("draft", "") if row["state"] == "draft" else ("fix", "")


def _full_doc(c: Context, request: Request, row: Row) -> dict:
    doc = doc_of(row, json.loads(row["data"]))
    mode, why = _mode(c, request, row)
    by = c.store.user(row["updated_by"]) if row["updated_by"] else None
    doc.update(title=title_of(doc["number"], doc["topic"]), mode=mode, editable=mode != "readonly",
               locked=why, problems=problems(doc, _other_numbers(c, row["course_id"], row["id"])),
               updated=row["updated"], updated_by=by["name"] if by else None, course=row["course_id"],
               answered=row["state"] != "draft" and c.store.rat_has_answers(row["id"]),
               changes=[{"at": ch["at"], "who": ch["name"], "summary": ch["summary"], "old": ch["old"],
                         "new": ch["new"], "reason": ch["reason"], "kind": ch["kind"]}
                        for ch in c.store.rat_changes(row["id"])[:100]])
    return doc


def new_draft_data(course: Row, number: int, rat_id: str) -> dict:
    return {
        "format": FORMAT,
        "course": {f: course[f] for f in ("code", "semester", "name")},
        "rat": {"id": rat_id, "number": number, "topic": "", "title": title_of(number, ""), "date": None,
                "irat": {"questions": ["q01"]}, "trat": {"questions": None, "scoring": "first_attempt"}},
        "questions": [{"id": "q01", "stem": "", "note": "", "correct": None,
                       "options": [{"id": chr(ord("a") + i), "text": ""} for i in range(DEFAULT_OPTIONS)]}],
    }


# ---- routes -------------------------------------------------------------------------
def _create(c: Context, course: Row, user: Row, topic: str = "", questions: list[dict] | None = None,
            number: int | None = None, date: str = "", copied_from: dict | None = None) -> str:
    """A new draft in the course, with `number` if it is free, else the next free one; returns its id."""
    course_id = course["id"]
    taken = _other_numbers(c, course_id, "")
    if not number or number in taken:
        number = max(taken, default=0) + 1
    rat_id = base = f"{course_id}-rat{number:02d}"
    k = 2
    while c.store.rat(rat_id):                     # ids are unique across courses
        rat_id, k = f"{base}-{k}", k + 1
    data = new_draft_data(course, number, rat_id)
    if questions:
        data["questions"] = questions
        data["rat"]["irat"]["questions"] = [q["id"] for q in questions]
    data["rat"].update(topic=topic, title=title_of(number, topic), date=date or None)
    if copied_from:
        data["rat"]["copied_from"] = copied_from
    c.store.save_rat(rat_id, course_id, data["rat"]["title"], None, data, number=number, user=user["id"])
    c.rats.changed(rat_id)
    return rat_id


@router.post("/courses/{course_id}/rats/new")
def new_rat(request: Request, course_id: str):
    """A new draft with the next free number, opened in the editor."""
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    return RedirectResponse(f"/rats/{_create(c, course, user)}/edit", status_code=303)


def copy_sources(c: Context, user: Row, course: Row) -> list[dict]:
    """The RATs `user` may copy into `course`: those of every course they are admin on
    (site admins: all), the same course code first, then newest semester; each with
    its course and its questions (for a look before copying)."""
    roles = c.store.roles(user["id"])
    courses = {co["id"]: co for co in c.store.courses()
               if user["site_admin"] or roles.get(co["id"]) == "admin"}
    out = []
    for row in c.store.rats():
        co = courses.get(row["course_id"])
        if co is None:
            continue
        doc = doc_of(row, json.loads(row["data"]))
        title = title_of(doc["number"], doc["topic"])
        where = f"{co['code']} {co['semester']} · {title}"
        copies = [copied_question(q, where) for q in doc["questions"]]
        out.append({"id": row["id"], "title": title, "state": row["state"], "where": where,
                    "course": co, "questions": doc["questions"], "number": doc["number"] or 0,
                    "copies": copies, "warnings": sum(1 for q in copies if q.get("history"))})
    out.sort(key=lambda r: (r["course"]["code"] != course["code"], r["course"]["id"] != course["id"],
                            _semester_key(r["course"]["semester"]), r["course"]["code"], r["number"]))
    return out


def copied_question(q: dict, where: str) -> dict:
    """A question as it goes into a copy: its text, note, options and image, the key it
    ended with (a single other option that gave the point is the corrected key), and its
    history: where its scoring was changed, so whoever uses it again checks it."""
    history = list(q.get("history") or [])
    correct, accepted = q["correct"], q.get("accepted") or []
    adjusted = not q.get("counts", True) or (accepted and set(accepted) != {correct})
    if adjusted:
        what = describe(q)
        if q.get("counts", True) and len(accepted) == 1:
            correct = accepted[0]
            what += " (the key was wrong: this copy has that option as the correct one)"
        history.append({"where": where, "what": what, "reason": q.get("scoring_reason") or ""})
    return {"id": q["id"], "stem": q["text"], "note": q["note"], "correct": correct, "options": q["options"],
            **({"image": q["image"]} if q.get("image") else {}), **({"history": history} if history else {})}


def _semester_key(semester: str) -> tuple:
    """Newest first: "2027V" (spring) before "2026H" (autumn) before "2026V"."""
    m = re.match(r"(\d{4})\s*([VHvh]?)", semester or "")
    if not m:
        return (0, 0)
    return (-int(m.group(1)), -1 if m.group(2).upper() == "H" else 0)


@router.get("/courses/{course_id}/rats/copy", response_class=HTMLResponse)
def copy_page(request: Request, course_id: str):
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    sources = copy_sources(c, user, course)
    groups: list[tuple[Row, list[dict]]] = []
    for r in sources:
        if not groups or groups[-1][0]["id"] != r["course"]["id"]:
            groups.append((r["course"], []))
        groups[-1][1].append(r)
    return c.templates.TemplateResponse(request, "copy_rat.html", {"course": course, "groups": groups})


@router.post("/courses/{course_id}/rats/copy")
def copy_rat(request: Request, course_id: str, source: str = Form(...)):
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    src = next((r for r in copy_sources(c, user, course) if r["id"] == source), None)
    if src is None:
        raise HTTPException(404, "Not found")
    data = json.loads(c.store.rat(source)["data"])
    questions = src["copies"]
    rat_id = _create(c, course, user, doc_of(c.store.rat(source), data)["topic"], questions,
                     copied_from={"id": source, "where": src["where"]})
    for q in questions:
        if q.get("image") and (images_dir(c, source) / q["image"]).is_file():
            images_dir(c, rat_id).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(images_dir(c, source) / q["image"], images_dir(c, rat_id) / q["image"])
    return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)


@router.get("/rats/{rat_id}/edit", response_class=HTMLResponse)
def edit_page(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    row = c.store.rat(rat_id)
    return c.templates.TemplateResponse(request, "editor.html", {
        "view": view, "rat": view.rat, "course": c.store.course(view.course_id),
        "doc": _full_doc(c, request, row), "limits": {"questions": MAX_QUESTIONS, "min_options": MIN_OPTIONS,
                                                       "max_options": MAX_OPTIONS}})


@router.get("/api/rats/{rat_id}")
def get_rat(request: Request, rat_id: str):
    c = ctx(request)
    c.rat_for(request, rat_id)
    return _full_doc(c, request, c.store.rat(rat_id))


@router.put("/api/rats/{rat_id}")
def save_rat(request: Request, rat_id: str, body: RatIn):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    row = c.store.rat(rat_id)
    mode, why = _mode(c, request, row)
    if mode == "readonly":
        raise HTTPException(409, why)
    old = json.loads(row["data"])
    data = apply(old, body, c.store.course(view.course_id))
    user = require_user(request)
    if mode == "fix":
        if _shape(data) != _shape(old):
            raise HTTPException(409, "The sheets are built: questions and options can't be added, removed or "
                                     "moved, and the correct option is changed under Scoring")
        if problems(doc_of(row, data), {}):
            raise HTTPException(409, "The sheets are built: a question can't be left without text or an "
                                     "option empty, and every formula must be closed")
    if c.store.save_draft(rat_id, body.revision, data["rat"]["title"], data["rat"]["date"], body.number,
                          data, user["id"]) is None:
        now = c.store.rat(rat_id)
        by = c.store.user(now["updated_by"]) if now["updated_by"] else None
        return {"ok": False, "error": "conflict", "revision": now["revision"],
                "hint": f"{by['name'] if by else 'Someone'} saved this RAT after you opened it. "
                        "Reload to see their changes (yours since then are not saved)."}
    if mode == "fix":
        _log_fixes(c, rat_id, user["id"], old, data)
    c.rats.changed(rat_id)
    return _full_doc(c, request, c.store.rat(rat_id))


def _shape(data: dict) -> list:
    """What printed sheets and their answer key depend on: the questions, their options
    and the correct one (the scoring is adjusted separately)."""
    by_id = {q["id"]: q for q in data.get("questions", [])}
    return [(qid, [o["id"] for o in by_id[qid]["options"]], by_id[qid].get("correct"))
            for qid in data["rat"]["irat"]["questions"]]


def _log_fixes(c: Context, rat_id: str, user: int, old: dict, new: dict) -> None:
    """Log what a save changed in a RAT whose sheets are built: one entry per field,
    merged while someone keeps typing in it."""
    def log(summary, before, after, qid=None):
        if (before or "") != (after or ""):
            c.store.log_rat_change(rat_id, user, "text", summary, qid, before, after, merge_minutes=10)
    log("The title", old["rat"].get("title"), new["rat"].get("title"))
    log("The date", old["rat"].get("date"), new["rat"].get("date"))
    before = {q["id"]: q for q in old["questions"]}
    for n, q in enumerate(new["questions"], 1):
        b = before[q["id"]]
        log(f"Question {n}: the text", b.get("stem"), q.get("stem"), q["id"])
        log(f"Question {n}: the note", b.get("note"), q.get("note"), q["id"])
        log(f"Question {n}: the image", b.get("image"), q.get("image"), q["id"])
        opts = {o["id"]: o["text"] for o in b["options"]}
        for o in q["options"]:
            log(f"Question {n}: an option", opts.get(o["id"]), o["text"], q["id"])


# ---- scoring, after the sheets are built ---------------------------------------------
class ScoringIn(BaseModel):
    question: str
    accepted: list[str]                 # the options that give the point
    counts: bool = True
    reason: str = Field("", max_length=1000)
    dry_run: bool = False


def describe(q: dict) -> str:
    """A question's scoring in words: "“8” gives the point", "doesn't count"."""
    if not q.get("counts", True):
        return "doesn't count"
    texts = {o["id"]: o["text"] for o in q["options"]}
    ids = [o["id"] for o in q["options"] if o["id"] in (set(q.get("accepted") or []) or {q.get("correct")})]
    names = [f"“{texts[i][:40]}”" for i in ids]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{joined} give{'s' if len(names) == 1 else ''} the point"


def _impact(c: Context, view, new_data: dict) -> dict:
    """What a scoring change does to the class: how many scores change, the average
    before and after (percent of the max), and how many scores were entered by hand
    (given out of the old max, so they don't follow)."""
    from .sheets import Sheets
    before = view.sheets.states()
    after = Sheets(parse_rat(new_data), view.key, c.store, c.media).states()
    scanned = [(b, a) for b, a in zip(before, after) if b["status"] != "not_scanned" and not b["no_sheet"]]

    def avg(xs):
        return round(100 * sum(xs) / len(xs), 1) if xs else None
    return {
        "changed": sum((b["points"], b["max_points"]) != (a["points"], a["max_points"]) for b, a in scanned),
        "students": len(scanned),
        "before": avg([b["points"] / b["max_points"] for b, _ in scanned if b["max_points"]]),
        "after": avg([a["points"] / a["max_points"] for _, a in scanned if a["max_points"]]),
        "max_before": before[0]["max_points"] if before else None,
        "max_after": after[0]["max_points"] if after else None,
        "hand_scores": sum(1 for b in before if b["no_sheet"] and b["no_sheet"]["kind"] == "score"),
    }


@router.post("/api/rats/{rat_id}/scoring")
def scoring(request: Request, rat_id: str, body: ScoringIn):
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state == "draft":
        raise HTTPException(409, "Before the sheets are built, mark the correct option in the editor")
    row = c.store.rat(rat_id)
    data = json.loads(row["data"])
    n, q = next(((i, q) for i, q in enumerate(
        (qq for qid in data["rat"]["irat"]["questions"] for qq in data["questions"] if qq["id"] == qid), 1)
        if q["id"] == body.question), (None, None))
    if q is None:
        raise HTTPException(404, "No such question")
    ids = [o["id"] for o in q["options"]]
    accepted = [i for i in ids if i in set(body.accepted)]
    if body.counts and not accepted:
        raise HTTPException(422, "At least one option has to give the point (or the question doesn't count)")
    if not body.dry_run and not body.reason.strip():
        raise HTTPException(422, "Say why the scoring changes: the reason is kept with the change")
    new = copy.deepcopy(data)
    nq = next(x for x in new["questions"] if x["id"] == body.question)
    for k in ("accepted", "counts", "scoring_reason"):
        nq.pop(k, None)
    if not (body.counts and accepted == [q.get("correct")]):          # anything but the printed key
        nq.update(accepted=accepted if body.counts else [], counts=body.counts,
                  scoring_reason=body.reason.strip())
    if describe(nq) == describe(q):
        raise HTTPException(422, "That is the scoring the question has already")
    impact = _impact(c, view, new)
    if body.dry_run:
        return {"ok": True, "impact": impact}
    user = require_user(request)
    c.store.save_rat_data(rat_id, new, row["title"], row["date"], user["id"], scores_changed=now())
    c.store.log_rat_change(rat_id, user["id"], "scoring", f"Question {n}: scoring", body.question,
                           describe(q), describe(nq), body.reason.strip())
    c.rats.changed(rat_id)
    return {"ok": True, "impact": impact, "doc": _full_doc(c, request, c.store.rat(rat_id))}


@router.post("/rats/{rat_id}/unlock")
def unlock(request: Request, rat_id: str):
    """Throw away built sheets nobody has answered, to change the questions again."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state != "printed":
        raise HTTPException(409, "Only a RAT with built sheets can be unlocked")
    try:
        build_ids = c.store.discard_sheets(rat_id)
    except ValueError:
        raise HTTPException(409, "Answers are in, so the questions stay as printed: adjust the scoring "
                                 "instead") from None
    for build_id in build_ids:
        shutil.rmtree(c.builds.folder / str(build_id), ignore_errors=True)
    c.store.log_rat_change(rat_id, require_user(request)["id"], "unlock",
                           "The built sheets were thrown away to change the questions")
    c.rats.changed(rat_id)
    return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)


# ---- images ---------------------------------------------------------------------------
MAX_IMAGE = 5 * 1024 * 1024


def image_ext(data: bytes) -> str | None:
    """"png" or "jpg" by the file's first bytes, else None."""
    return ("png" if data.startswith(b"\x89PNG\r\n\x1a\n")
            else "jpg" if data.startswith(b"\xff\xd8\xff") else None)


def images_dir(c: Context, rat_id: str):
    """data/images/<rat id>/: the files its questions' `image` names."""
    return c.data / "images" / rat_id


@router.post("/api/rats/{rat_id}/images")
def upload_image(request: Request, rat_id: str, image: UploadFile = File(...)):
    c = ctx(request)
    c.rat_for(request, rat_id, need="admin")
    data = image.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, f"The image is larger than {MAX_IMAGE // 2**20} MB")
    ext = image_ext(data)
    if ext is None:
        raise HTTPException(422, "Only PNG and JPG images can be added (save other formats as PNG first)")
    name = f"{secrets.token_hex(8)}.{ext}"
    folder = images_dir(c, rat_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return {"name": name, "url": image_url(rat_id, name)}


@router.get("/rats/{rat_id}/images/{name}")
def get_image(request: Request, rat_id: str, name: str):
    c = ctx(request)
    c.rat_for(request, rat_id)
    path = images_dir(c, rat_id) / name
    if not IMAGE.match(name) or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="image/png" if name.endswith(".png") else "image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.post("/rats/{rat_id}/preview")
def preview(request: Request, rat_id: str):
    """One sample sheet with the real LaTeX, for the editor's *Preview sheet*."""
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    if not shutil.which("pdflatex"):
        return {"ok": False, "error": "pdflatex is not installed on the server", "question": None, "log": ""}
    out = c.builds.preview(view.id)
    if out["ok"]:
        out["url"] = f"/rats/{view.id}/preview.pdf?v={c.builds.preview_pdf(view.id).stat().st_mtime_ns}"
    return out


@router.get("/rats/{rat_id}/preview.pdf")
def preview_pdf(request: Request, rat_id: str):
    c = ctx(request)
    view = c.rat_for(request, rat_id)
    path = c.builds.preview_pdf(view.id)
    if not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="application/pdf", headers={"Cache-Control": "no-store"})


@router.post("/rats/{rat_id}/delete")
def delete_rat(request: Request, rat_id: str):
    """Delete a draft (a RAT whose sheets aren't built)."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state != "draft":
        raise HTTPException(409, "Only a RAT without sheets can be deleted")
    for build_id in c.store.delete_rat(rat_id):
        shutil.rmtree(c.builds.folder / str(build_id), ignore_errors=True)
    shutil.rmtree(images_dir(c, rat_id), ignore_errors=True)
    c.rats.changed(rat_id)
    return RedirectResponse(f"/courses/{view.course_id}", status_code=303)
