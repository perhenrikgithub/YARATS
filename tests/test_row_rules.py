"""Row classification rules (spec section 6), without the image pipeline."""
import pytest

pytest.importorskip("cv2")

from yarats.omr_prototype import REASONS, classify, review_reason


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
