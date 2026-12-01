"""A course's results: every RAT with sheets, every student, in one table (the scores
page and its CSV, the course page's Scores card). A column per RAT: in each cell the
student's iRAT score, tRAT score and the RAT's total; first, each student's total over
the RATs.

A RAT's total is a percentage: the iRAT and the tRAT weighted by the course's
`trat_weight` (30 % tRAT, 70 % iRAT unless changed). A RAT without a tRAT, or whose
tRAT was cancelled, has "-" for the tRAT and its total is the iRAT alone. A student's
total is the average of their RAT totals, over the RATs that count; with the course's
`best_rats` set to n, over only their best n of those (each student their own best;
the others are marked `dropped`).

A RAT counts (is in the total and the download) only when it is ready; the table
greys out the others with why (`why`):
    iRAT   every sheet finished (read, reviewed and accepted, or marked by hand)
    tRAT   closed or cancelled (or none planned)
    both   not left out by hand (`rats.in_scores`: a RAT nobody took, say)
"""
from __future__ import annotations

from ..ratmd import split_title
from .context import Context
from .status import Status


def course_scores(c: Context, course_id: str) -> dict:
    """{"rats": [{id, title, label ("RAT 3"), topic, max, trat (None, or {state, max}),
    finished, sheets, in_scores, included, why, stale}], "students": [{id, name, login,
    team, total (percent or None), cells: [{irat, trat ("-": none), total, dropped (not
    among their best n)}] (one per RAT)}], "weight" (the tRAT's percent), "best" (n, or
    None: every RAT counts), "any" (a RAT to download), "stale": [titles]}.
    A student's team is the one they have now (each RAT keeps the team printed on its
    sheets)."""
    roster = c.store.enrollments(course_id)
    course = c.store.course(course_id)
    weight, best = course["trat_weight"] / 100, course["best_rats"]
    views = [v for v in c.rats.all(course_id) if v.state in ("printed", "closed")]
    views.sort(key=lambda v: (v.row["number"] or split_title(v.rat.title)[0] or 0, v.rat.title))
    rats, cells, by_student = [], [], {}
    for v in views:
        number, topic = split_title(v.rat.title)
        number = v.row["number"] or number
        states = v.sheets.states()
        changed, exported = v.row["scores_changed"], v.row["exported"]
        finished = sum(s["status"] == Status.DONE.value for s in states)
        top = states[0]["max_points"] if states else 0
        state = v.row["trat_state"]
        team_sheets = bool(c.store.team_sheets(v.id))
        counts = team_sheets and state != "cancelled"            # the tRAT is part of the total
        trat = {"state": state, "max": c.trat.max_points(v)} if team_sheets else None
        why = ("Left out by hand" if not v.row["in_scores"]
               else "Nothing scanned or marked yet" if not finished
               else f"{len(states) - finished} of {len(states)} sheets not finished yet"
               if finished < len(states)
               else "The tRAT hasn't been held" if counts and state is None
               else "The tRAT is still open" if counts and state == "open"
               else None)
        rats.append({"id": v.id, "title": v.rat.title, "label": f"RAT {number}" if number else v.rat.title,
                     "number": number, "topic": topic, "max": top, "trat": trat, "trat_counts": counts,
                     "finished": finished, "sheets": len(states), "in_scores": bool(v.row["in_scores"]),
                     "included": why is None, "why": why,
                     "stale": bool(changed and exported and exported <= changed)})
        tscores = c.trat.student_scores(v, states) if counts else {}
        col = {}
        for s in states:
            sid = s["student"]["id"]
            irat = s["points"] if s["status"] == Status.DONE.value else None
            tr = tscores.get(sid, {}).get("points") if counts else "-"
            col[sid] = {"irat": irat, "trat": tr,
                        "total": _total(irat, top, tr, trat["max"] if trat else 0, weight,
                                        closed=state == "closed")}
            st = s["student"]
            by_student.setdefault(sid, {"id": sid, "name": st["name"], "login": st["student_no"],
                                        "team": roster[sid]["team"] if sid in roster else st["team"]})
        cells.append(col)
    empty = {"irat": None, "trat": None, "total": None}
    for s in by_student.values():
        s["cells"] = [dict(col.get(s["id"], empty), dropped=False) for col in cells]
        mine = sorted((cell for cell, r in zip(s["cells"], rats)
                       if r["included"] and cell["total"] is not None),
                      key=lambda cell: cell["total"], reverse=True)
        kept, dropped = (mine[:best], mine[best:]) if best else (mine, [])
        for cell in dropped:
            cell["dropped"] = True                              # not among their best n
        counted = [cell["total"] for cell in kept]
        s["total"] = round(sum(counted) / len(counted), 1) if counted else None
    students = sorted(by_student.values(), key=lambda s: (s["name"].split()[-1].lower() if s["name"] else "",
                                                          s["name"]))
    return {"rats": rats, "students": students, "weight": round(weight * 100), "best": best,
            "any": any(r["included"] for r in rats), "stale": [r["title"] for r in rats if r["stale"]]}


def _total(irat, irat_max: int, trat, trat_max: int, weight: float, closed: bool) -> float | None:
    """A RAT's total for one student, in percent (one decimal). Without a tRAT ("-"),
    the iRAT alone; a tRAT score missing once the tRAT is closed (a student with no
    team card) counts as no tRAT too."""
    if irat is None or not irat_max:
        return None
    i = irat / irat_max
    if trat == "-" or not trat_max or (trat is None and closed):
        return round(100 * i, 1)
    if trat is None:
        return None
    return round(100 * ((1 - weight) * i + weight * trat / trat_max), 1)
