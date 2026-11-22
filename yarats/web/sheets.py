"""Each sheet's state for the pages and the API: stored answers + answer key +
latest scan (+ a no-sheet mark) -> status, section, rows, pending questions and score.

All sheets' states come from a few queries (states()); pages compute them once per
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
from .status import Section, Status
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
              scan: sqlite3.Row | None | bool = False, no_sheet: sqlite3.Row | None | bool = False,
              page: sqlite3.Row | None | bool = False) -> dict:
        """One sheet. `stored`, `scan`, `no_sheet` and `page` can be passed in when
        already fetched (False means: look it up)."""
        s = self[sid]
        stored = self.store.answers(sid) if stored is None else stored
        scan = self.store.latest_scan(sid) if scan is False else scan
        no_sheet = self.store.no_sheet().get(sid) if no_sheet is False else no_sheet
        page = self.store.assigned_pages().get(sid) if page is False else page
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
        from_pdf = bool(scan and scan["page_id"])
        needs_confirm = bool(scan and not scan["confirmed"])     # every scan is confirmed or accepted
        status = Status.of(bool(stored), grade.pending, not needs_confirm)
        points = grade.points
        if not scan and no_sheet:                               # marked 0, or a score by hand
            status, points = Status.DONE, no_sheet["points"]
        section, label, badge = _place(status, scan, no_sheet, any(r["auto"] == "review" for r in rows))
        st = s.student
        return {
            "ok": True, "sheet_id": sid, "sheet_id_display": display(sid),
            "student": {"id": st.id, "name": st.name, "student_no": st.student_no, "team": st.team},
            "status": status.value, "status_label": label, "status_badge": badge,
            "section": section.value, "from_pdf": from_pdf, "blank": bool(scan and scan["blank"]),
            "no_sheet": ({"kind": no_sheet["kind"], "points": no_sheet["points"]}
                         if no_sheet and not scan else None),
            "points": points, "max_points": grade.max_points, "pending": grade.pending,
            "needs_confirm": needs_confirm,
            "scanned_at": scan["created"] if scan else None,
            "overlay": Media.url(prefix, "overlay") if prefix else None,
            "image": Media.url(prefix) if prefix else (Media.url(page["image"]) if page else None),
            "rows": rows,
        }

    def states(self) -> list[dict]:
        """Every sheet, in answer-key order."""
        answers, scans = self.store.all_answers(), self.store.latest_scans()
        marks, pages = self.store.no_sheet(), self.store.assigned_pages()
        return [self.state(sid, answers.get(sid, {}), scans.get(sid), marks.get(sid), pages.get(sid))
                for sid in self.key.by_id]

    def listed(self, states: list[dict]) -> list[dict]:
        """For the phone list: what needs doing first, then by team and name."""
        return sorted(states, key=lambda st: (Status(st["status"]).order,
                                              self[st["sheet_id"]].student.team_sort_key,
                                              st["student"]["name"]))

    @staticmethod
    def sections(states: list[dict]) -> dict[str, list[dict]]:
        """For the Sheets page: section -> its sheets, alphabetical by surname."""
        out = {sec.value: [] for sec in Section}
        for st in sorted(states, key=lambda st: surname_key(st["student"]["name"])):
            out[st["section"]].append(st)
        return out

    @staticmethod
    def flagged_order(states: list[dict]) -> list[str]:
        """Flagged sheets in review order (by surname): the review goes through these."""
        return [st["sheet_id"] for st in Sheets.sections(states)[Section.FLAGGED.value]]

    @staticmethod
    def progress(states: list[dict]) -> dict:
        count = {s: sum(st["status"] == s.value for st in states) for s in Status}
        flagged = [st for st in states if st["section"] == Section.FLAGGED.value]
        return {"expected": len(states),
                "scanned": len(states) - count[Status.NOT_SCANNED],
                "needs_ta": count[Status.NEEDS_TA],
                "to_confirm": count[Status.TO_CONFIRM],
                "done": count[Status.DONE],
                "missing": count[Status.NOT_SCANNED],
                "finished": count[Status.DONE],
                "flagged": len(flagged),
                "flagged_left": sum(st["status"] != Status.DONE.value for st in flagged)}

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


def _place(status: Status, scan, no_sheet, flagged_rows: bool) -> tuple[Section, str, str]:
    """A sheet's section on the Sheets page, and its badge (label, style)."""
    if scan:
        pdf = bool(scan["page_id"])
        if scan["blank"]:
            return Section.BLANK, "Blank", "muted"
        section = Section.FLAGGED if flagged_rows else Section.CLEAN
        if status == Status.NEEDS_TA:
            return section, "Flagged", "warn"
        if status == Status.TO_CONFIRM:
            return section, "Ready to accept" if pdf else "Ready to confirm", "info"
        return section, "Accepted" if flagged_rows else "Clean", "ok"
    if no_sheet:
        return Section.NO_SHEET, "Marked 0" if no_sheet["kind"] == "zero" else "Score entered by hand", "ok"
    if status == Status.NOT_SCANNED:
        return Section.NOT_SCANNED, "Not scanned", "muted"
    if status == Status.DONE:
        return Section.NO_SHEET, "Entered by hand", "ok"
    return Section.NO_SHEET, "Partly entered", "warn"


_NORDIC = str.maketrans({"æ": "z\x01", "ø": "z\x02", "å": "z\x03", "ä": "z\x01", "ö": "z\x02"})


def surname_key(name: str) -> tuple[str, str]:
    """Sort by surname (the last word of the name), then the whole name, with
    Norwegian Æ Ø Å after Z."""
    parts = name.lower().split()
    return ((parts[-1] if parts else "").translate(_NORDIC), name.lower().translate(_NORDIC))
