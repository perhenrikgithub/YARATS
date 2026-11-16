"""Each sheet's state for the pages and the API: stored answers + answer key +
latest scan -> status, rows, pending questions and score.

All sheets' states come from two queries (states()); pages compute them once per
request and derive the progress counts from the same list.
"""
from __future__ import annotations

import sqlite3

from ..grading import grade_sheet
from ..key import AnswerKey, KeySheet
from ..ratfile import Rat
from ..scan import REASONS, review_reason
from ..sheet_ids import display
from .media import Media
from .status import Status
from .store import Store


class Sheets:
    def __init__(self, rat: Rat, key: AnswerKey, store: Store, media: Media):
        self.rat, self.key, self.store, self.media = rat, key, store, media

    def __contains__(self, sheet_id: str) -> bool:
        return sheet_id in self.key.by_id

    def __getitem__(self, sheet_id: str) -> KeySheet:
        return self.key.by_id[sheet_id]

    def option_counts(self, sheet_id: str) -> list[int] | None:
        s = self.key.get(sheet_id)
        return s.option_counts if s else None

    # ---- state -------------------------------------------------------------
    def state(self, sid: str, stored: dict[int, sqlite3.Row] | None = None,
              scan: sqlite3.Row | None | bool = False) -> dict:
        """One sheet. `stored` and `scan` can be passed in when already fetched
        (scan=False means: look it up)."""
        s = self[sid]
        stored = self.store.answers(sid) if stored is None else stored
        scan = self.store.latest_scan(sid) if scan is False else scan
        grade = grade_sheet(self.rat, s, {p: r["final"] for p, r in stored.items()})
        prefix = scan["image"] if scan else None
        rows = []
        for q, g in zip(s.questions, grade.rows):
            r = stored.get(q.position)
            reason = (r["reason"] or review_reason(r["states"])) if r and r["auto"] == "review" else ""
            rows.append({
                "position": q.position,
                "options": s.letters(q.position),
                "states": r["states"] if r else None,
                "auto": r["auto"] if r else None,
                "final": r["final"] if r else None,
                "source": r["source"] if r else None,
                "reason": reason,
                "reason_text": REASONS.get(reason, ""),
                "correct": g.correct,
                "crop": Media.url(prefix, f"row{q.position}") if prefix and r and r["states"] else None,
            })
        needs_confirm = bool(scan and not scan["confirmed"])     # every scan is confirmed by a TA
        status = Status.of(bool(stored), grade.pending, not needs_confirm)
        st = s.student
        return {
            "ok": True, "sheet_id": sid, "sheet_id_display": display(sid),
            "student": {"id": st.id, "name": st.name, "student_no": st.student_no, "team": st.team},
            "status": status.value, "status_label": status.label, "status_badge": status.badge,
            "points": grade.points, "max_points": grade.max_points, "pending": grade.pending,
            "needs_confirm": needs_confirm,
            "scanned_at": scan["created"] if scan else None,
            "overlay": Media.url(prefix, "overlay") if prefix else None,
            "rows": rows,
        }

    def states(self) -> list[dict]:
        """Every sheet, in answer-key order."""
        answers, scans = self.store.all_answers(), self.store.latest_scans()
        return [self.state(sid, answers.get(sid, {}), scans.get(sid)) for sid in self.key.by_id]

    def listed(self, states: list[dict]) -> list[dict]:
        """For lists: what needs doing first, then by team and name."""
        return sorted(states, key=lambda st: (Status(st["status"]).order,
                                              self[st["sheet_id"]].student.team_sort_key,
                                              st["student"]["name"]))

    @staticmethod
    def progress(states: list[dict]) -> dict:
        count = {s: sum(st["status"] == s.value for st in states) for s in Status}
        return {"expected": len(states),
                "scanned": len(states) - count[Status.NOT_SCANNED],
                "needs_ta": count[Status.NEEDS_TA],
                "to_confirm": count[Status.TO_CONFIRM],
                "done": count[Status.DONE],
                "missing": count[Status.NOT_SCANNED]}

    # ---- images ------------------------------------------------------------
    def drop_images(self, sid: str) -> None:
        """Photos are only kept while a sheet is being reviewed: once the TA
        confirms (or retakes) it, every image of that sheet goes, also those of
        replaced scans."""
        self.media.delete_sheet(sid)
        self.store.forget_images(sid)

    def drop_confirmed_images(self) -> None:
        """Images left over from confirmed sheets (from earlier versions)."""
        for sid in self.store.confirmed_sheets():
            self.drop_images(sid)
