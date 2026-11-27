"""Row classification rules (spec section 6), without the image pipeline."""
import pytest

pytest.importorskip("cv2")

from yarats.scan.rules import (
    FILLED,
    MARGIN,
    REASONS,
    UNCERTAIN,
    Thresholds,
    classify,
    classify_row,
    fit_letter,
    review_reason,
)


@pytest.mark.parametrize("states,result,reason", [
    ("F...", "A", ""),
    ("..F.", "C", ""),
    ("FF..", "review", "multiple"),   # old bubble + X in the new one
    ("....", "review", "empty"),      # nothing found: never blank automatically
    (".?..", "review", "faint"),
    ("?F..", "review", "multiple"),
    (".....", "review", "empty"),
])
def test_rows(states, result, reason):
    assert classify(states) == result
    if result == "review":
        assert review_reason(states) == reason and REASONS[reason]


def test_scanner_never_returns_blank():
    for states in ("..", "...", "....", "....."):
        assert classify(states) == "review"


# ---- guard band and re-reads ----------------------------------------------------
@pytest.mark.parametrize("darkness,result,reason", [
    ([0.8, 0.0, 0.0, 0.0], "A", ""),
    ([FILLED + MARGIN / 2, 0.0, 0.0, 0.0], "review", "borderline"),     # barely filled
    ([0.8, UNCERTAIN - MARGIN / 2, 0.0, 0.0], "review", "borderline"),  # smudge near the limit
    ([0.0, 0.0, 0.0, 0.0], "review", "empty"),
])
def test_guard_band(darkness, result, reason):
    row = classify_row(1, darkness)
    assert (row.result, row.reason) == (result, reason)


def test_rereads_must_agree():
    clear = [0.0, 0.8, 0.0, 0.0]
    assert classify_row(1, clear, ["B", "B", "B", "B"]).result == "B"
    row = classify_row(1, clear, ["B", "B", "review", "B"])
    assert (row.result, row.reason) == ("review", "unstable")
    assert classify_row(1, clear, ["B", "C"]).reason == "unstable"
    # a row already going to review keeps its own reason
    assert classify_row(1, [0.8, 0.8, 0, 0], ["A"]).reason == "multiple"


def test_fit_letter_ignores_ring_darkness():
    # a re-read with a slightly shifted fit catches some printed ring: still the same answer
    assert fit_letter("F?..") == "A"
    assert fit_letter("?.F?") == "C"
    # a different, missing or second filled bubble is a real disagreement
    assert fit_letter("....") == "review"
    assert fit_letter("F.F.") == "review"


def test_thresholds_can_be_passed():
    # a light mark at 0.08: uncertain with the phone-era cut-offs, filled with today's
    row = [0.08, 0.0, 0.0, 0.0]
    assert classify_row(1, row, t=Thresholds(filled=0.10, uncertain=0.06, margin=0.02)).reason == "faint"
    assert classify_row(1, row).result == "A"
