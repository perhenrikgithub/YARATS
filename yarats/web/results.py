"""A course's results: every RAT with sheets, every student, in one table (the scores
page and its CSV, the course page's Scores card). A RAT with team sheets has a second
column, its tRAT (docs/trat-plan.md).

A column is in the download only when it is ready, and the table greys out the others
with why (`why`):
    iRAT   every sheet finished (read, reviewed and accepted, or marked by hand)
    tRAT   closed (or cancelled: each student's iRAT score counts for it)
    both   not left out by hand (`rats.in_scores`: a RAT nobody took, say)
A student's iRAT cell is there once their sheet is finished; a tRAT cell once the tRAT
is closed or cancelled, or set by hand (trat.py). Otherwise the cell is empty.
"""
from __future__ import annotations

from ..ratmd import split_title
from .context import Context
from .status import Status


def course_scores(c: Context, course_id: str) -> dict:
    """{"rats": [{id, title, max, finished, sheets, stale, trat, in_scores}], "columns": [{rat
    id, title, kind ("irat" or "trat"), label ("iRAT 3", "tRAT 3"), topic, max, finished,
    sheets, included, why}], "students": [{id, name, login, team, cells: [points or None,
    ...] (one per column)}], "any": bool (a column to download), "stale": [titles]}. A
    student's team is the one they have now (each RAT keeps the team printed on its sheets)."""
    roster = c.store.enrollments(course_id)
    views = [v for v in c.rats.all(course_id) if v.state in ("printed", "closed")]
    views.sort(key=lambda v: (v.row["number"] or split_title(v.rat.title)[0] or 0, v.rat.title))
    rats, columns, by_student = [], [], {}
    for v in views:
        number, topic = split_title(v.rat.title)
        number = v.row["number"] or number
        labels = {k: f"{k[0]}RAT {number}" if number else f"{v.rat.title} · {k[0]}RAT"
                  for k in ("irat", "trat")}
        states = v.sheets.states()
        changed, exported = v.row["scores_changed"], v.row["exported"]
        finished = sum(s["status"] == Status.DONE.value for s in states)
        by_hand = not v.row["in_scores"]
        rat = {"id": v.id, "title": v.rat.title, "max": states[0]["max_points"] if states else 0,
               "finished": finished, "sheets": len(states), "trat": None, "in_scores": not by_hand,
               "stale": bool(changed and exported and exported <= changed)}
        rats.append(rat)
        why = ("Left out by hand" if by_hand
               else "Nothing scanned or marked yet" if not finished
               else f"{len(states) - finished} of {len(states)} sheets not finished yet"
               if finished < len(states)
               else None)
        cells = {s["student"]["id"]: s["points"] if s["status"] == Status.DONE.value else None
                 for s in states}
        columns.append({"rat": v.id, "title": v.rat.title, "kind": "irat", "label": labels["irat"],
                        "topic": topic, "max": rat["max"], "finished": finished, "sheets": len(states),
                        "included": why is None, "why": why, "cells": cells})
        if c.store.team_sheets(v.id):
            state = v.row["trat_state"]
            scores = c.trat.student_scores(v, states)
            tcells = {sid: sc["points"] for sid, sc in scores.items()}
            rat["trat"] = {"state": state, "max": c.trat.max_points(v)}
            why = ("Left out by hand" if by_hand
                   else "The tRAT hasn't been held" if state is None
                   else "The tRAT is still open" if state == "open"
                   else None)
            columns.append({"rat": v.id, "title": v.rat.title, "kind": "trat", "label": labels["trat"],
                            "topic": topic, "max": rat["trat"]["max"],
                            "finished": sum(p is not None for p in tcells.values()), "sheets": len(states),
                            "included": why is None, "why": why, "cells": tcells})
        for s in states:
            st = s["student"]
            by_student.setdefault(st["id"], {"id": st["id"], "name": st["name"], "login": st["student_no"],
                                             "team": roster[st["id"]]["team"] if st["id"] in roster
                                             else st["team"]})
    for s in by_student.values():
        s["cells"] = [col["cells"].get(s["id"]) for col in columns]
    for col in columns:
        del col["cells"]
    students = sorted(by_student.values(), key=lambda s: (s["name"].split()[-1].lower() if s["name"] else "",
                                                          s["name"]))
    return {"rats": rats, "columns": columns, "students": students,
            "any": any(col["included"] for col in columns), "stale": [r["title"] for r in rats if r["stale"]]}
