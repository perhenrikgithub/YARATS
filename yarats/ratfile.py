"""Load and validate RAT files (format "yarats/rat-v1") and roster files.

A RAT file holds one week's RAT plus the questions it uses. Options have stable
ids ("a", "b", ...) so stored answers stay valid if the text of an option is
edited later. Exactly one option per question is correct.

Question slots that are not filled in yet (empty stem/option text, or no correct
option) are reported as drafts. They are warnings, not errors, so an unfinished
file can still be printed as a preview; build with strict=True to refuse them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .latex_text import bad_math, unbalanced_dollars
from .layout import LETTERS, load_layout

FORMAT = "yarats/rat-v1"
MAX_STUDENTS, MAX_NAME = 3000, 200               # in one roster; characters in a name, login or team
MAX_QUESTIONS = load_layout().max_questions     # what the answer grid holds
MIN_OPTIONS, MAX_OPTIONS = 2, len(LETTERS)


class RatFileError(ValueError):
    pass


@dataclass
class Option:
    id: str
    text: str


@dataclass
class Question:
    id: str
    stem: str
    options: list[Option]
    correct: str | None
    tags: list[str] = field(default_factory=list)
    image: str | None = None
    note: str = ""                    # for the authors; never printed
    accepted: list[str] = field(default_factory=list)   # scoring adjusted: the options giving the point
    counts: bool = True               # scoring adjusted: False = the question doesn't count
    scoring_reason: str = ""

    @property
    def points_for(self) -> set[str]:
        """The options that give the point: `accepted` once the scoring is adjusted, else the correct one."""
        return set(self.accepted) if self.accepted else {self.correct} - {None}

    @property
    def is_draft(self) -> bool:
        return (not self.stem.strip() or self.correct is None
                or any(not o.text.strip() for o in self.options))


@dataclass
class Rat:
    id: str
    title: str
    date: str | None
    irat_questions: list[str]
    trat_questions: list[str]
    weighting_irat: float
    weighting_trat: float
    trat_scoring: str
    course: dict
    questions: dict[str, Question]
    warnings: list[str] = field(default_factory=list)

    def irat(self) -> list[Question]:
        return [self.questions[q] for q in self.irat_questions]

    def trat(self) -> list[Question]:
        return [self.questions[q] for q in self.trat_questions]

    def all(self) -> list[tuple[Question, str]]:
        """Every question in the order written, with where it is: "both", "irat" or "trat"."""
        return [(self.questions[q], where_of(q, self.irat_questions, self.trat_questions))
                for q in merged_order(self.irat_questions, self.trat_questions, list(self.questions))]


def merged_order(irat: list[str], trat: list[str] | None, written: list[str] = ()) -> list[str]:
    """The iRAT's and the tRAT's questions as one list, in the order written: as in
    `written` (the file's questions) if that agrees with both lists, else the iRAT's,
    with each question only on the tRAT after the tRAT question before it."""
    out = list(irat)
    if trat is None:
        return out
    used = set(irat) | set(trat)
    order = [q for q in written if q in used]
    if (len(order) == len(used) and [q for q in order if q in set(irat)] == list(irat)
            and [q for q in order if q in set(trat)] == list(trat)):
        return order
    prev = None
    for qid in trat:
        if qid not in out:
            out.insert(out.index(prev) + 1 if prev is not None else 0, qid)
        prev = qid
    return out


def where_of(qid: str, irat: list[str], trat: list[str] | None) -> str:
    """"both", "irat" (only on the iRAT) or "trat" (only on the tRAT)."""
    on_trat = trat is None or qid in trat
    return "both" if qid in irat and on_trat else "irat" if qid in irat else "trat"


def _req(d: dict, key: str, where: str):
    if key not in d:
        raise RatFileError(f"{where}: missing '{key}'")
    return d[key]


def parse_rat(data: dict, strict: bool = False, text_checks: bool = True) -> Rat:
    """A RAT from its JSON document; RatFileError if it isn't one. `warnings` lists what
    would print oddly (a lone $, a command a formula may not use, a draft question);
    without `text_checks` those checks of the text are skipped (the tRAT's phones, which
    ask every few seconds and show no text: about half the time of a parse)."""
    if data.get("format") != FORMAT:
        raise RatFileError(f"format must be '{FORMAT}', got {data.get('format')!r}")
    warnings: list[str] = []

    questions: dict[str, Question] = {}
    for i, q in enumerate(_req(data, "questions", "file")):
        where = f"questions[{i}]"
        qid = _req(q, "id", where)
        where = f"question '{qid}'"
        if qid in questions:
            raise RatFileError(f"{where}: duplicate id")
        opts = [Option(_req(o, "id", where), o.get("text", "")) for o in _req(q, "options", where)]
        if not MIN_OPTIONS <= len(opts) <= MAX_OPTIONS:
            raise RatFileError(f"{where}: needs {MIN_OPTIONS}-{MAX_OPTIONS} options, has {len(opts)}")
        ids = [o.id for o in opts]
        if len(set(ids)) != len(ids):
            raise RatFileError(f"{where}: duplicate option ids {ids}")
        correct = q.get("correct")
        if correct is not None and correct not in ids:
            raise RatFileError(f"{where}: correct option '{correct}' is not one of {ids}")
        accepted = [a for a in q.get("accepted") or [] if a in ids]
        question = Question(qid, q.get("stem", ""), opts, correct, q.get("tags", []), q.get("image"),
                            q.get("note") or "", accepted,
                            bool(q.get("counts", True)), q.get("scoring_reason") or "")
        for text in ([question.stem] + [o.text for o in opts]) if text_checks else ():
            if unbalanced_dollars(text):
                warnings.append(f"{where}: odd number of $ in {text!r}")
            if bad := bad_math(text):
                warnings.append(f"{where}: {', '.join(bad)} not allowed in a formula, "
                                f"printed as text: {text!r}")
        if question.is_draft:
            warnings.append(f"{where}: not filled in yet (draft)")
        questions[qid] = question

    r = _req(data, "rat", "file")
    irat = _req(_req(r, "irat", "rat"), "questions", "rat.irat")
    trat_cfg = r.get("trat", {}) or {}
    trat = irat if trat_cfg.get("questions") is None else trat_cfg["questions"]   # null: the iRAT's
    for name, lst in (("irat", irat), ("trat", trat)):
        missing = [q for q in lst if q not in questions]
        if missing:
            raise RatFileError(f"rat.{name}: unknown question ids {missing}")
        if len(set(lst)) != len(lst):
            raise RatFileError(f"rat.{name}: a question is listed twice")
    if not 1 <= len(irat) <= MAX_QUESTIONS:
        raise RatFileError(f"rat.irat: 1-{MAX_QUESTIONS} questions allowed, has {len(irat)}")
    if len(trat) > MAX_QUESTIONS:
        raise RatFileError(f"rat.trat: at most {MAX_QUESTIONS} questions allowed, has {len(trat)}")

    w = r.get("weighting", {"irat": 0.7, "trat": 0.3})
    if abs(w["irat"] + w["trat"] - 1) > 1e-9:
        raise RatFileError("rat.weighting: irat + trat must be 1")

    rat = Rat(
        id=_req(r, "id", "rat"), title=_req(r, "title", "rat"), date=r.get("date"),
        irat_questions=irat, trat_questions=trat,
        weighting_irat=w["irat"], weighting_trat=w["trat"],
        trat_scoring=trat_cfg.get("scoring", "first_attempt"),
        course=data.get("course", {}), questions=questions, warnings=warnings,
    )
    if strict and any(rat.questions[q].is_draft for q in set(irat) | set(trat)):
        raise RatFileError("strict build: some questions are not filled in:\n  " + "\n  ".join(warnings))
    return rat


def load_rat(path: str | Path, strict: bool = False) -> Rat:
    with open(path, encoding="utf-8") as f:
        return parse_rat(json.load(f), strict=strict)


@dataclass
class Student:
    id: str
    name: str
    student_no: str
    team: str | None = None      # team number, kept as text ("3")

    @property
    def team_sort_key(self) -> tuple:
        t = self.team or ""
        return (0, int(t), "") if t.isdecimal() else (1, 0, t)


def check_roster(students: list[Student]) -> list[Student]:
    """The roster, if no sheet or page would suffer from it: at most MAX_STUDENTS students,
    and ids, names, logins and teams of at most MAX_NAME characters; else RatFileError."""
    if len(students) > MAX_STUDENTS:
        raise RatFileError(f"{len(students)} students: a roster has at most {MAX_STUDENTS}")
    for n, s in enumerate(students, 1):
        if any(len(v or "") > MAX_NAME for v in (s.id, s.name, s.student_no, s.team)):
            raise RatFileError(f"student {n} has an id, name, login or team of more than {MAX_NAME} "
                               "characters")
    return students


def load_roster(path: str | Path) -> list[Student]:
    """A Canvas group roster export (.csv, see canvas.py), or roster JSON:
    {"students": [{"id", "name", "student_no", "team"}]}, where team is a number
    (1, 2, ...); the JSON is for tests and offline use."""
    if str(path).lower().endswith(".csv"):
        from .canvas import roster_from_groups
        return check_roster(roster_from_groups(path))
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    students = [Student(str(s["id"]), str(s["name"]), str(s["student_no"]),
                        None if s.get("team") is None else str(s["team"]))
                for s in data["students"]]
    ids = [s.id for s in students]
    if len(set(ids)) != len(ids):
        raise RatFileError("roster: duplicate student ids")
    return check_roster(students)
