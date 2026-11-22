"""A sheet's status: what is left to do with it. One place for its label, its
badge style and its order in lists (the pages and app.js use these)."""
from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    NEEDS_TA = "needs_ta"          # flagged rows: a TA has to judge them
    TO_CONFIRM = "to_confirm"      # nothing open, waiting for Confirm (phone) or Accept (PDF)
    NOT_SCANNED = "not_scanned"
    DONE = "done"

    @property
    def label(self) -> str:
        return _LABELS[self]

    @property
    def badge(self) -> str:
        """CSS class of the status badge (app.css: .badge.<class>)."""
        return _BADGES[self]

    @property
    def order(self) -> int:
        """Lists show what needs doing first."""
        return list(Status).index(self)

    @classmethod
    def of(cls, scanned: bool, pending: list[int], confirmed: bool) -> Status:
        if not scanned:
            return cls.NOT_SCANNED
        if pending:
            return cls.NEEDS_TA
        return cls.DONE if confirmed else cls.TO_CONFIRM


_LABELS = {Status.NEEDS_TA: "Flagged", Status.TO_CONFIRM: "Ready to confirm",
           Status.NOT_SCANNED: "Not scanned", Status.DONE: "Done"}
_BADGES = {Status.NEEDS_TA: "warn", Status.TO_CONFIRM: "info",
           Status.NOT_SCANNED: "muted", Status.DONE: "ok"}


class Section(str, Enum):
    """Where a sheet is listed on the Sheets page (a scanned PDF's view of a RAT)."""
    FLAGGED = "flagged"            # its scan sent rows to a TA (also once they are answered)
    CLEAN = "clean"                # every row read automatically
    BLANK = "blank"                # no mark anywhere: scores 0
    NO_SHEET = "no_sheet"          # never scanned, but finished by a TA: marked 0, score or answers by hand
    NOT_SCANNED = "not_scanned"

    @property
    def title(self) -> str:
        return {"flagged": "Flagged", "clean": "Clean", "blank": "Blank", "no_sheet": "No sheet",
                "not_scanned": "Not scanned"}[self.value]
