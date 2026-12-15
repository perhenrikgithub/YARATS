"""Each sheet's state for the pages and the API: stored answers + answer key +
latest scan (+ a no-sheet mark) -> status, section, rows, pending questions and score.

All sheets' states come from a few queries (states()); pages compute them once per
request and derive the progress counts from the same list.
"""
from __future__ import annotations

from ..grading import grade_sheet
from ..key import AnswerKey, KeySheet
from ..ratfile import Rat
from ..scan import REASONS, review_reason
from ..sheet_ids import display
from .media import Media
from .status import Section, Status
from .store import Row, Store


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
    def state(self, sid: str, stored: dict[int, Row] | None = None,
              scan: Row | None | bool = False, no_sheet: Row | None | bool = False,
              page: Row | None | bool = False) -> dict:
        """One sheet. `stored`, `scan`, `no_sheet` and `page` can be passed in when
        already fetched (False means: look it up)."""
        s = self[sid]
        stored = self.store.answers(sid) if stored is None else stored
        scan = self.store.latest_scan(sid) if scan is False else scan
        no_sheet = self.store.no_sheet(self.key.rat_id).get(sid) if no_sheet is False else no_sheet
        page = self.store.assigned_pages(self.key.rat_id).get(sid) if page is False else page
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
                "question": g.question_id,
                "option": g.option_id,                      # the option as written (decoded), or None
                "source": r["source"] if r else None,
                "reason": reason,
                "reason_text": REASONS.get(reason, ""),
                "correct": g.correct,
                "counts": g.counts,
                "crop": Media.url(prefix, f"row{q.position}") if prefix and r and r["states"] else None,
            })
        needs_accept = bool(scan and not scan["confirmed"])     # a flagged scan waits for Accept
        status = Status.of(bool(stored), grade.pending, not needs_accept)
        points = grade.points
        if not scan and no_sheet:                               # marked 0, or a score by hand
            status, points = Status.DONE, no_sheet["points"]
        section, label, badge = _place(status, scan, no_sheet, any(r["auto"] == "review" for r in rows))
        st = s.student
        return {
            "ok": True, "sheet_id": sid, "sheet_id_display": display(sid), "rat_id": self.key.rat_id,
            "student": {"id": st.id, "name": st.name, "student_no": st.student_no, "team": st.team},
            "status": status.value, "status_label": label, "status_badge": badge,
            "section": section.value, "blank": bool(scan and scan["blank"]),
            "no_sheet": ({"kind": no_sheet["kind"], "points": no_sheet["points"]}
                         if no_sheet and not scan else None),
            "points": points, "max_points": grade.max_points, "pending": grade.pending,
            "needs_accept": needs_accept,
            "scanned_at": scan["created"] if scan else None,
            "overlay": Media.url(prefix, "overlay") if prefix else None,
            "image": (Media.url(prefix) if prefix
                      else Media.url(page["image"]) if page and page["image"] else None),
            "rows": rows,
        }

    def states(self) -> list[dict]:
        """Every sheet, in answer-key order."""
        rid = self.key.rat_id
        answers, scans = self.store.all_answers(rid), self.store.latest_scans(rid)
        marks, pages = self.store.no_sheet(rid), self.store.assigned_pages(rid)
        return [self.state(sid, answers.get(sid, {}), scans.get(sid), marks.get(sid), pages.get(sid))
                for sid in self.key.by_id]

    @staticmethod
    def sections(states: list[dict]) -> dict[str, list[dict]]:
        """For the sheet list: section -> its sheets, alphabetical by surname."""
        out = {sec.value: [] for sec in Section}
        for st in sorted(states, key=lambda st: surname_key(st["student"]["name"])):
            out[st["section"]].append(st)
        return out

    @staticmethod
    def flagged_order(states: list[dict]) -> list[str]:
        """Flagged sheets in review order (by surname): the review goes through these."""
        return [st["sheet_id"] for st in Sheets.sections(states)[Section.FLAGGED.value]]

    @staticmethod
    def next_flagged(states: list[dict], after: str = "", held: set[str] = frozenset()) -> str | None:
        """The next flagged sheet that isn't finished, in review order after `after`
        (wrapping round), preferring those nobody else has open (`held`); if the only ones
        left are open elsewhere, the first of them. None when every flagged sheet is done."""
        order = Sheets.flagged_order(states)
        done = {st["sheet_id"] for st in states if st["status"] == Status.DONE.value}
        start = order.index(after) + 1 if after in order else 0
        left = [sid for sid in order[start:] + order[:start] if sid not in done]
        free = [sid for sid in left if sid not in held]
        return (free or left or [None])[0]

    @staticmethod
    def progress(states: list[dict]) -> dict:
        count = {s: sum(st["status"] == s.value for st in states) for s in Status}
        flagged = [st for st in states if st["section"] == Section.FLAGGED.value]
        return {"expected": len(states),
                "finished": count[Status.DONE],
                "not_scanned": count[Status.NOT_SCANNED],
                "flagged": len(flagged),
                "flagged_left": sum(st["status"] != Status.DONE.value for st in flagged)}


def _place(status: Status, scan, no_sheet, flagged_rows: bool) -> tuple[Section, str, str]:
    """A sheet's section in the sheet list, and its badge (label, style)."""
    if scan:
        if scan["blank"]:
            return Section.BLANK, "Blank", "muted"
        section = Section.FLAGGED if flagged_rows else Section.CLEAN
        if status == Status.NEEDS_TA:
            return section, "Flagged", "warn"
        if status == Status.TO_ACCEPT:
            return section, "Ready to accept", "info"
        return section, "Accepted" if flagged_rows else "Clean", "ok"
    if no_sheet:
        return Section.NO_SHEET, ("No sheet: 0" if no_sheet["kind"] in ("absent", "zero")
                                  else "Score entered by hand"), "ok"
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
