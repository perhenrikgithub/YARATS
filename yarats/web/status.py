"""A sheet's status (what is left to do with it) and its section in the sheet list."""
from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    NEEDS_TA = "needs_ta"          # flagged rows without an answer: a TA has to judge them
    TO_ACCEPT = "to_accept"        # every row answered, waiting for the TA's Accept
    NOT_SCANNED = "not_scanned"
    DONE = "done"

    @classmethod
    def of(cls, scanned: bool, pending: list[int], accepted: bool) -> Status:
        """`scanned`: the sheet has answers (from a scan or entered by hand)."""
        if not scanned:
            return cls.NOT_SCANNED
        if pending:
            return cls.NEEDS_TA
        return cls.DONE if accepted else cls.TO_ACCEPT


class Section(str, Enum):
    """Where a sheet is listed on its RAT's sheet list."""
    FLAGGED = "flagged"            # its scan sent rows to a TA (also once they are answered)
    CLEAN = "clean"                # every row read automatically
    BLANK = "blank"                # no mark anywhere: scores 0
    NO_SHEET = "no_sheet"          # never scanned, but finished by a TA: absent, marked 0, a score or
                                   # answers by hand
    NOT_SCANNED = "not_scanned"

    @property
    def title(self) -> str:
        return {"flagged": "Flagged", "clean": "Clean", "blank": "Blank", "no_sheet": "No sheet",
                "not_scanned": "Not scanned"}[self.value]
