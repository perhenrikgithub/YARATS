"""How the class answered a RAT's iRAT questions, for the results page and its exports
(statpages.py). The counting and the flags are yarats/stats.py; this module finds the
answers.

    live       from the finished sheets (Sheets.states: each row's decoded option).
               A student without a sheet (absent, or a score by hand) is left out
    archived   from the snapshot kept in `rats.results` when the course was archived
               (snapshot(), called by courses.py), since the sheets and answers go
               then: how many chose each option, and how many sheets there were; no
               names. A RAT archived before snapshots existed has none

The item matrix (every student's answer per question) is for the staff only and only
while the course has its students; it is never part of a snapshot or an export for
the class.
"""
from __future__ import annotations

import json

from ..stats import QuestionStats, question_stats, tally
from .db import now
from .rats import RatView
from .status import Status

SNAPSHOT = "yarats/results-v1"


def _taken(states: list[dict]) -> list[dict]:
    """The sheets of students who took the RAT: all but those marked as having no sheet."""
    return [st for st in states if not st["no_sheet"]]


def _finished(states: list[dict]) -> list[dict]:
    return [st for st in _taken(states) if st["status"] == Status.DONE.value]


def _chosen(state: dict) -> dict[str, str | None]:
    return {r["question"]: r["option"] for r in state["rows"]}


def snapshot(view: RatView, states: list[dict] | None = None) -> dict:
    """What is kept of a RAT's results once its course is archived (JSON-ready)."""
    states = view.sheets.states() if states is None else states
    done = _finished(states)
    return {"format": SNAPSHOT, "at": now(), "finished": len(done), "sheets": len(_taken(states)),
            "counts": tally(view.rat, [_chosen(st) for st in done])}


def results(view: RatView, states: list[dict] | None = None) -> dict:
    """{"questions": [QuestionStats], "finished" (sheets counted), "sheets" (sheets of
    students who took it), "archived" (from the snapshot), "at" (when the snapshot was
    made), "kept" (False: archived without a snapshot, nothing to show)}."""
    if view.state == "archived":
        snap = json.loads(view.row["results"]) if view.row["results"] else None
        if not snap or snap.get("format") != SNAPSHOT:
            return {"questions": [], "finished": 0, "sheets": 0, "archived": True, "at": None, "kept": False}
        return {"questions": question_stats(view.rat, snap["counts"]), "finished": snap["finished"],
                "sheets": snap["sheets"], "archived": True, "at": snap["at"], "kept": True}
    snap = snapshot(view, states)
    return {"questions": question_stats(view.rat, snap["counts"]), "finished": snap["finished"],
            "sheets": snap["sheets"], "archived": False, "at": None, "kept": True}


def answer_matrix(view: RatView, questions: list[QuestionStats],
                  states: list[dict] | None = None) -> list[list]:
    """Rows for a CSV, staff only: per finished sheet, the student and, per question, the
    letter of the option chosen (in written order; empty: blank) and 1/0 for correct."""
    states = view.sheets.states() if states is None else states
    letters = {q.id: {o.id: o.letter for o in q.options} for q in questions}
    right = {q.id: q.question.points_for for q in questions}
    head = ["student_id", "name", "login", "team"]
    for q in questions:
        head += [f"Q{q.number}", f"Q{q.number} correct"]
    rows = [head]
    for st in sorted(_finished(states), key=lambda st: st["student"]["name"].lower()):
        chosen = _chosen(st)
        s = st["student"]
        row = [s["id"], s["name"], s["student_no"], s["team"] or ""]
        for q in questions:
            option = chosen.get(q.id)
            row += ([letters[q.id].get(option, ""), int(option in right[q.id])] if option else ["", ""])
        rows.append(row)
    return rows
