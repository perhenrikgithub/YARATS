"""A course's results: every RAT with sheets, every student, in one table (the scores
page and its CSV, the course page's Scores card). The tRAT's column goes here too
(docs/trat-plan.md).

A score is there once the student's sheet is finished (read, reviewed and accepted, or
marked by hand); otherwise the cell is empty.
"""
from __future__ import annotations

from ..ratmd import split_title
from .context import Context
from .status import Status


def course_scores(c: Context, course_id: str) -> dict:
    """{"rats": [{id, title, max, finished, sheets, stale}], "students": [{id, name, login,
    team, cells: [points or None, ...]}], "any": bool, "stale": [titles]}. A student's team is
    the one they have now (each RAT keeps the team printed on its sheets)."""
    roster = c.store.enrollments(course_id)
    views = [v for v in c.rats.all(course_id) if v.state in ("printed", "closed")]
    views.sort(key=lambda v: (v.row["number"] or split_title(v.rat.title)[0] or 0, v.rat.title))
    rats, by_student = [], {}
    for i, v in enumerate(views):
        states = v.sheets.states()
        changed, exported = v.row["scores_changed"], v.row["exported"]
        rats.append({"id": v.id, "title": v.rat.title, "max": states[0]["max_points"] if states else 0,
                     "finished": sum(s["status"] == Status.DONE.value for s in states), "sheets": len(states),
                     "stale": bool(changed and exported and exported <= changed)})
        for s in states:
            st = s["student"]
            entry = by_student.setdefault(st["id"], {"id": st["id"], "name": st["name"],
                                                     "login": st["student_no"],
                                                     "team": roster[st["id"]]["team"] if st["id"] in roster
                                                     else st["team"],
                                                     "cells": [None] * len(views)})
            entry["cells"][i] = s["points"] if s["status"] == Status.DONE.value else None
    students = sorted(by_student.values(), key=lambda s: (s["name"].split()[-1].lower() if s["name"] else "",
                                                          s["name"]))
    return {"rats": rats, "students": students, "any": any(r["finished"] for r in rats),
            "stale": [r["title"] for r in rats if r["stale"]]}
