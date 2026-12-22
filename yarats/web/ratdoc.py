"""A RAT as the site works on it: the stored `yarats/rat-v1` document (rats.data)
and the simpler shape the editor edits (number, topic, date, questions with text,
note, options and the correct one), turned into each other on every save.

Each question is on the iRAT and the tRAT ("both"), or on one of them only ("irat",
"trat"): the editor has one list, in the order written; the document has the two
lists, `rat.irat.questions` and `rat.trat.questions` (null when it is the iRAT's).

    doc_of / apply       stored document <-> the editor's shape
    problems             what stops *Build sheets* (an empty text, no correct option, ...)
    create_draft         a new draft in a course (New RAT, a copy, a Markdown import)
    copy_sources         the RATs someone may copy into a course, as copies
    rescore / impact     adjusting a question's scoring after the sheets are built
    log_fixes            the change log of text fixed after the sheets are built
    images_dir           data/images/<rat id>/, the questions' images
    in_use / confirm_words / confirmed   whether a RAT's built sheets can still be thrown
                         away, and what an admin types to confirm it once they were downloaded

No routes here (editor.py and mdfiles.py are the routes). Errors are DocError, which
the routes turn into 422 or 409.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..latex_text import bad_math, unbalanced_dollars
from ..ratfile import FORMAT, MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS, merged_order, parse_rat, where_of
from ..ratmd import DEFAULT_OPTIONS, MAX_TEXT, split_title, title_of
from .context import Context
from .store import Row

ID = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
IMAGE = re.compile(r"^[0-9a-f]{16}\.(png|jpg)$")
MAX_IMAGE = 5 * 1024 * 1024
MAX_IMAGES = 200             # image files kept for one RAT, unused ones too
MAX_DRAFTS = 60              # drafts in one course


class DocError(ValueError):
    """A change no RAT can have; `status` is the HTTP status the route answers with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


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
    where: Literal["both", "irat", "trat"] = "both"                    # on the iRAT and/or the tRAT


class TeamRatIn(BaseModel):
    has: bool = True                                                   # the RAT has a tRAT


class RatIn(BaseModel):
    revision: int
    number: int | None = None
    topic: str = Field("", max_length=200)
    date: str = ""
    questions: list[QuestionIn]
    team_rat: TeamRatIn | None = None                                  # None: as it is


def doc_of(row: Row, data: dict) -> dict:
    """The editor's view of a stored RAT."""
    r = data.get("rat", {})
    number, topic = split_title(r.get("title", ""))
    number = row["number"] or r.get("number") or number
    topic = r.get("topic", topic)
    by_id = {q["id"]: q for q in data.get("questions", [])}
    irat, trat = lists(data)
    return {
        "id": row["id"], "revision": row["revision"], "state": row["state"],
        "has_trat": bool(row["has_trat"]),
        "number": number, "topic": topic, "date": r.get("date") or "",
        "questions": [{"id": q["id"], "where": where_of(q["id"], irat, trat),
                       "text": q.get("stem", ""), "note": q.get("note", ""),
                       "correct": q.get("correct"),
                       "options": [{"id": o["id"], "text": o.get("text", "")} for o in q.get("options", [])],
                       "image": q.get("image"),
                       "image_url": image_url(row["id"], q["image"]) if q.get("image") else None,
                       "accepted": q.get("accepted") or [], "counts": q.get("counts", True),
                       "scoring_reason": q.get("scoring_reason") or "", "history": q.get("history") or []}
                      for q in (by_id[qid] for qid in merged_order(irat, trat, list(by_id)) if qid in by_id)],
        "copied_from": r.get("copied_from"),
    }


def lists(data: dict) -> tuple[list[str], list[str] | None]:
    """The stored iRAT and tRAT question lists (the tRAT's None: the iRAT's)."""
    r = data.get("rat", {})
    irat = (r.get("irat") or {}).get("questions") or [q["id"] for q in data.get("questions", [])]
    return irat, (r.get("trat") or {}).get("questions")


def split_lists(questions: list[dict]) -> tuple[list[str], list[str] | None]:
    """Questions with `where` -> (the iRAT's ids, the tRAT's ids or None when they are the same)."""
    irat = [q["id"] for q in questions if q.get("where", "both") != "trat"]
    trat = [q["id"] for q in questions if q.get("where", "both") != "irat"]
    return irat, None if trat == irat else trat


def image_url(rat_id: str, name: str) -> str:
    return f"/rats/{rat_id}/images/{name}"


def image_ext(data: bytes) -> str | None:
    """"png" or "jpg" by the file's first bytes, else None (a PDF: pdf_to_png first)."""
    return ("png" if data.startswith(b"\x89PNG\r\n\x1a\n")
            else "jpg" if data.startswith(b"\xff\xd8\xff") else None)


PDF_DPI = 200                # a PDF figure becomes a PNG at this resolution
PDF_MAX_SIDE = 2400          # pixels


def pdf_to_png(data: bytes) -> bytes | None:
    """A PDF figure (its first page) as a PNG, white margins trimmed; None if it can't
    be read. Figures from LaTeX documents often are PDFs."""
    if not data.startswith(b"%PDF"):
        return None
    try:
        import cv2
        import numpy as np
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        try:
            page = doc[0]
            w, h = page.get_size()
            scale = min(PDF_DPI / 72, PDF_MAX_SIDE / max(w, h, 1))
            img = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_numpy()
        finally:
            doc.close()
        gray = img[..., :3].min(axis=2)
        ys, xs = np.nonzero(gray < 245)                             # what isn't white
        if len(xs):
            pad = 8
            img = img[max(ys.min() - pad, 0):ys.max() + pad + 1, max(xs.min() - pad, 0):xs.max() + pad + 1]
        bgr = cv2.cvtColor(np.ascontiguousarray(img[..., :3]), cv2.COLOR_RGB2BGR)
        ok, png = cv2.imencode(".png", bgr)
        return png.tobytes() if ok else None
    except Exception:                       # a damaged PDF, or no renderer installed
        return None


def images_dir(c: Context, rat_id: str):
    """data/images/<rat id>/: the files its questions' `image` names."""
    return c.data / "images" / rat_id


def apply(data: dict, rat: RatIn, course: Row) -> dict:
    """The stored document with the editor's changes; DocError for a shape no sheet can have."""
    irat, trat = split_lists([q.model_dump() for q in rat.questions])
    if not 1 <= len(irat) <= MAX_QUESTIONS:
        raise DocError(f"The iRAT has 1 to {MAX_QUESTIONS} questions")
    if trat is not None and len(trat) > MAX_QUESTIONS:
        raise DocError(f"The tRAT has at most {MAX_QUESTIONS} questions")
    if rat.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rat.date):
        raise DocError("The date must be YYYY-MM-DD")
    seen: set[str] = set()
    questions = []
    before = {q["id"]: q for q in data.get("questions", [])}
    for q in rat.questions:
        ids = [o.id for o in q.options]
        if (not ID.match(q.id) or q.id in seen or not MIN_OPTIONS <= len(ids) <= MAX_OPTIONS
                or len(set(ids)) != len(ids) or not all(ID.match(i) for i in ids)):
            raise DocError(f"Question {len(questions) + 1}: needs {MIN_OPTIONS} to {MAX_OPTIONS} "
                           "options and ids that are unique")
        if q.image is not None and not IMAGE.match(q.image):
            raise DocError(f"Question {len(questions) + 1}: not an uploaded image")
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
    r["irat"] = {**(r.get("irat") or {}), "questions": irat}
    r["trat"] = {**(r.get("trat") or {"scoring": "first_attempt"}), "questions": trat}
    out["questions"] = questions
    return out


def shape(data: dict) -> list:
    """What printed sheets and their answer key depend on: the questions, their options
    and the correct one (the scoring is adjusted separately)."""
    by_id = {q["id"]: q for q in data.get("questions", [])}
    irat, trat = lists(data)
    return [(qid, [o["id"] for o in by_id[qid]["options"]], by_id[qid].get("correct"))
            for qid in irat] + [trat if trat is None else list(trat)]


# ---- problems --------------------------------------------------------------------
def problems(doc: dict, numbers: dict[int, str]) -> list[dict]:
    """What stops *Build sheets*: [{"q": question number or None, "field", "text"}].
    `numbers`: the numbers the course's other RATs have, and their titles."""
    out = []
    n = doc["number"]
    if n and n in numbers:
        out.append({"q": None, "field": "number", "text": f"{numbers[n]} has number {n} already"})
    if doc.get("has_trat", True) and not any(q.get("where", "both") != "irat" for q in doc["questions"]):
        out.append({"q": None, "field": "trat",
                    "text": "The tRAT has no questions. Put at least one question on the tRAT, "
                            "or turn the Team RAT off on the left"})
    for i, q in enumerate(doc["questions"], 1):
        if not doc.get("has_trat", True) and q.get("where") == "trat":
            out.append({"q": i, "field": "where", "text": "tRAT only, but this RAT has no Team RAT"})
        if not q["text"].strip():
            out.append({"q": i, "field": "text", "text": "The question has no text"})
        empty = sum(1 for o in q["options"] if not o["text"].strip())
        if empty:
            out.append({"q": i, "field": "options",
                        "text": f"{empty} empty option{'s' if empty != 1 else ''}"})
        if q["correct"] not in {o["id"] for o in q["options"]}:
            out.append({"q": i, "field": "correct", "text": "No correct option marked"})
        texts = [q["text"]] + [o["text"] for o in q["options"]]
        if any(unbalanced_dollars(t) for t in texts):
            out.append({"q": i, "field": "text", "text": "An odd number of $: a formula isn't closed"})
        bad = list(dict.fromkeys(b for t in texts for b in bad_math(t)))
        if bad:
            out.append({"q": i, "field": "text", "text": f"A formula uses {', '.join(bad)}, which the sheets "
                        "don't allow: it would be printed as plain text"})
    return out


def other_numbers(c: Context, course_id: str, rat_id: str) -> dict[int, str]:
    """The numbers the course's RATs other than `rat_id` have -> their titles."""
    out = {}
    for r in c.store.rats(course_id):
        if r["id"] != rat_id:
            n = r["number"] or split_title(r["title"])[0]
            if n:
                out[n] = r["title"]
    return out


def in_use(c: Context, rat_id: str) -> bool:
    """A sheet of the RAT is scanned, marked by hand or scratched: its built sheets stay."""
    return (c.store.rat_has_answers(rat_id) or bool(c.store.no_sheet(rat_id))
            or c.store.has_scratches(rat_id))


def confirm_words(row: Row) -> str:
    """What an admin types to confirm throwing away a RAT's downloaded sheets: "RAT 4"
    (or its title, without a number)."""
    number = row["number"] or split_title(row["title"])[0]
    return f"RAT {number}" if number else row["title"]


def confirmed(row: Row, typed: str) -> bool:
    """Whether `typed` is confirm_words, give or take case and spaces."""
    def tidy(t: str) -> str:
        return " ".join(t.split()).casefold()
    return bool(typed.strip()) and tidy(typed) == tidy(confirm_words(row))


def rat_problems(c: Context, rat_id: str) -> list[dict]:
    """A stored RAT's problems (also what *Build sheets* checks)."""
    row = c.store.rat(rat_id)
    return problems(doc_of(row, json.loads(row["data"])), other_numbers(c, row["course_id"], rat_id))


# ---- new drafts and copies ---------------------------------------------------------
def new_draft_data(course: Row, number: int, rat_id: str) -> dict:
    return {
        "format": FORMAT,
        "course": {f: course[f] for f in ("code", "semester", "name")},
        "rat": {"id": rat_id, "number": number, "topic": "", "title": title_of(number, ""), "date": None,
                "irat": {"questions": ["q01"]}, "trat": {"questions": None, "scoring": "first_attempt"}},
        "questions": [{"id": "q01", "stem": "", "note": "", "correct": None,
                       "options": [{"id": chr(ord("a") + i), "text": ""} for i in range(DEFAULT_OPTIONS)]}],
    }


def create_draft(c: Context, course: Row, user: Row, topic: str = "", questions: list[dict] | None = None,
                 number: int | None = None, date: str = "", copied_from: dict | None = None,
                 has_trat: bool = True) -> str:
    """A new draft in the course, with `number` if it is free, else the next free one; returns its id.
    DocError if the course has MAX_DRAFTS drafts."""
    course_id = course["id"]
    if sum(r["state"] == "draft" for r in c.store.rats(course_id)) >= MAX_DRAFTS:
        raise DocError(f"The course has {MAX_DRAFTS} drafts already. Delete some first", 409)
    taken = other_numbers(c, course_id, "")
    if not number or number in taken:
        number = max(taken, default=0) + 1
    rat_id = base = f"{course_id}-rat{number:02d}"
    k = 2
    while c.store.rat(rat_id):                     # ids are unique across courses
        rat_id, k = f"{base}-{k}", k + 1
    data = new_draft_data(course, number, rat_id)
    if questions:
        irat, trat = split_lists(questions)
        if not irat:                                    # every one tRAT only: they all go on both
            irat, trat = [q["id"] for q in questions], None
        data["questions"] = [{k: v for k, v in q.items() if k != "where"} for q in questions]
        data["rat"]["irat"]["questions"] = irat
        data["rat"]["trat"]["questions"] = trat
    data["rat"].update(topic=topic, title=title_of(number, topic), date=date or None)
    if copied_from:
        data["rat"]["copied_from"] = copied_from
    c.store.save_rat(rat_id, course_id, data["rat"]["title"], None, data, number=number, user=user["id"])
    if not has_trat:
        c.store.update_rat(rat_id, has_trat=False)
    return rat_id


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
                    "has_trat": bool(row["has_trat"]),
                    "course": co, "questions": doc["questions"], "number": doc["number"] or 0,
                    "topic": doc["topic"], "copies": copies,
                    "warnings": sum(1 for q in copies if q.get("history"))})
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
    return {"id": q["id"], "where": q.get("where", "both"), "stem": q["text"], "note": q["note"],
            "correct": correct, "options": q["options"],
            **({"image": q["image"]} if q.get("image") else {}), **({"history": history} if history else {})}


def _semester_key(semester: str) -> tuple:
    """Newest first: "2027V" (spring) before "2026H" (autumn) before "2026V"."""
    m = re.match(r"(\d{4})\s*([VHvh]?)", semester or "")
    if not m:
        return (0, 0)
    return (-int(m.group(1)), -1 if m.group(2).upper() == "H" else 0)


# ---- after the sheets are built: text fixes and scoring -------------------------------
def log_fixes(c: Context, rat_id: str, user: int, old: dict, new: dict) -> None:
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


def describe(q: dict) -> str:
    """A question's scoring in words: "“8” gives the point", "doesn't count"."""
    if not q.get("counts", True):
        return "doesn't count"
    texts = {o["id"]: o["text"] for o in q["options"]}
    ids = [o["id"] for o in q["options"] if o["id"] in (set(q.get("accepted") or []) or {q.get("correct")})]
    names = [f"“{texts[i][:40]}”" for i in ids]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{joined} give{'s' if len(names) == 1 else ''} the point"


def rescore(data: dict, question: str, accepted: list[str], counts: bool,
            reason: str) -> tuple[int, dict, dict, dict]:
    """A question's scoring changed: (its number, the question before, the new document,
    the question after). DocError for no such question, nothing giving the point, or
    the scoring it has already."""
    by_id = {q["id"]: q for q in data["questions"]}
    found = next(((i, by_id[qid]) for i, qid in enumerate(merged_order(*lists(data), list(by_id)), 1)
                  if qid == question and qid in by_id), None)
    if found is None:
        raise DocError("No such question", 404)
    n, q = found
    ids = [o["id"] for o in q["options"]]
    accepted = [i for i in ids if i in set(accepted)]
    if counts and not accepted:
        raise DocError("At least one option has to give the point (or the question doesn't count)")
    new = copy.deepcopy(data)
    nq = next(x for x in new["questions"] if x["id"] == question)
    for k in ("accepted", "counts", "scoring_reason"):
        nq.pop(k, None)
    if not (counts and accepted == [q.get("correct")]):          # anything but the printed key
        nq.update(accepted=accepted if counts else [], counts=counts, scoring_reason=reason.strip())
    if describe(nq) == describe(q):
        raise DocError("That is the scoring the question has already")
    return n, q, new, nq


def impact(c: Context, view, new_data: dict) -> dict:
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
