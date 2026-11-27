"""How a row is read, from each bubble's darkness above the sheet's empty level.

Row rules (spec section 6):
    exactly one clearly filled bubble, nothing uncertain  -> automatic
    anything else                                         -> TA review
That includes a row with no marks at all: every student is expected to answer
every question, so an empty-looking row usually means a mark too faint to read
(a dot, a light pencil tick). The scanner never decides "blank" on its own;
the TA confirms it. A changed answer (solid old bubble + X in the new one)
likewise always reaches the TA, as a row with more than one mark.

Two extra checks guard the automatic rows against misreads (spec NFR2):
    borderline  a bubble's darkness lies within the margin of a cut-off, so a
                little more or less light would have changed the reading
    unstable    the row is read again with the sheet fitted from each set of
                three of the four corner markers; if any of them finds a different
                filled bubble (or none, or two), the position of the sheet in the
                image isn't certain enough. Uncertain-level darkness in those
                re-reads is ignored: a slightly shifted fit catches some of the
                printed ring, which is not a different answer
Both send the row to the TA instead of guessing.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..layout import LETTERS
from .result import RowRead


@dataclass(frozen=True)
class Thresholds:
    """Darkness above the sheet's empty-bubble level. Calibrated on the printer-scan
    testbed (tests/scans, 2026-11-27: 300 dpi grayscale on a campus printer): empty
    bubbles stay within +0.002 (the scanner whitens the paper); blacked-in fills read
    0.65-0.85, usual fills 0.33-0.79 (pencil from 0.08), an X 0.16-0.29, light strokes
    0.045-0.17 (pencil the lowest). A scanner that leaves more noise sends more rows to
    the TA as faint or borderline, rather than reading a wrong letter."""
    filled: float = 0.03      # above: F (clearly marked)
    uncertain: float = 0.015  # above: ? (something there)
    margin: float = 0.008     # guard band around both cut-offs


DEFAULT = Thresholds()
FILLED, UNCERTAIN, MARGIN = DEFAULT.filled, DEFAULT.uncertain, DEFAULT.margin

# Why a row went to the TA, shown in the review screen.
REASONS = {
    "empty": "No answer found. Look for a faint mark, or tap Blank",
    "faint": "Faint or unclear mark",
    "multiple": "More than one mark",
    "borderline": "Mark close to the limit. Check it",
    "unstable": "Scanner gave different readings for this row. Check it",
    "rescan": "Read differently when the sheet was scanned again. Check it",
}


def review_reason(states: str | None) -> str:
    """Key of REASONS for a row the reader sent to review, from its bubble states."""
    if not states:
        return ""
    if "F" in states:
        return "multiple"
    return "faint" if "?" in states else "empty"


def classify(states: str) -> str:
    """A letter when exactly one bubble is clearly filled and nothing is uncertain,
    otherwise "review". Never "blank": only a TA decides that a row is blank."""
    if states.count("F") == 1 and "?" not in states:
        return LETTERS[states.index("F")]
    return "review"


def fit_letter(states: str) -> str:
    """The answer a re-read with a different marker fit points to: the one clearly
    filled bubble, else "review". Uncertain bubbles don't count here (see unstable)."""
    return LETTERS[states.index("F")] if states.count("F") == 1 else "review"


def bubble_states(darkness: list[float], t: Thresholds = DEFAULT) -> str:
    return "".join("F" if v > t.filled else "?" if v > t.uncertain else "." for v in darkness)


def confidence(darkness: list[float], t: Thresholds = DEFAULT) -> float:
    """How far the row's closest bubble is from a cut-off (FR9). Below the margin a
    small change in light or position could change the reading."""
    return round(min(min(abs(v - t.filled), abs(v - t.uncertain)) for v in darkness), 3)


def is_blank(darkness: list[list[float]], t: Thresholds = DEFAULT) -> bool:
    """A sheet with no mark anywhere: every bubble stays clearly below the
    `uncertain` cut-off (by the margin). Such a sheet scores 0 without a TA; a sheet
    with only some empty rows still sends each of them to the TA."""
    return all(v < t.uncertain - t.margin for row in darkness for v in row)


def classify_row(position: int, darkness: list[float], other_readings: list[str] = (),
                 t: Thresholds = DEFAULT) -> RowRead:
    """Classify one row from each bubble's darkness above the empty level.
    `other_readings` are fit_letter() results for the same row read with the sheet
    fitted differently; any disagreement sends the row to review."""
    states = bubble_states(darkness, t)
    result = classify(states)
    if result == "review":
        reason = review_reason(states)
    elif confidence(darkness, t) < t.margin:
        result, reason = "review", "borderline"
    elif any(r != result for r in other_readings):
        result, reason = "review", "unstable"
    else:
        reason = ""
    return RowRead(position, states, result, [round(v, 3) for v in darkness], reason)
