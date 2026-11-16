"""A sheet's status: what is left to do with it. One place for its label, its
badge style and its order in lists (the pages and app.js use these)."""
from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    NEEDS_TA = "needs_ta"          # flagged rows: a TA has to judge them
    TO_CONFIRM = "to_confirm"      # read cleanly, waiting for the Confirm tap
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


_LABELS = {Status.NEEDS_TA: "Needs TA", Status.TO_CONFIRM: "Ready to confirm",
           Status.NOT_SCANNED: "Not scanned", Status.DONE: "Done"}
_BADGES = {Status.NEEDS_TA: "warn", Status.TO_CONFIRM: "info",
           Status.NOT_SCANNED: "muted", Status.DONE: "ok"}
