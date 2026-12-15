"""The question statistics (yarats/stats.py): shares of those who answered, blanks left
out, options by their written order, the easy and hard flags at their boundaries."""
from __future__ import annotations

import json

from yarats.ratfile import load_rat, parse_rat
from yarats.stats import FLAGS, percent, question_stats, tally

from .conftest import write_filled_rat


def _rat(tmp_path):
    return load_rat(write_filled_rat(tmp_path))


def _sheets(qid: str, **chosen: int) -> list[dict]:
    """Sheets where `count` students chose each option of question `qid` (blank: None)."""
    out = []
    for option, count in chosen.items():
        out += [{qid: None if option == "blank" else option}] * count
    return out


def test_shares_are_of_those_who_answered_and_blanks_are_left_out(tmp_path):
    rat = _rat(tmp_path)
    counts = tally(rat, _sheets("m2", a=3, b=5, c=1, d=1, blank=4))
    q = question_stats(rat, counts)[1]                    # m2: correct is b
    assert q.number == 2 and q.id == "m2"
    assert q.answered == 10
    assert [(o.letter, o.count, o.share, o.correct) for o in q.options] == [
        ("A", 3, 30, False), ("B", 5, 50, True), ("C", 1, 10, False), ("D", 1, 10, False)]
    assert q.correct_share == 50
    assert q.most_chosen_wrong.letter == "A"


def test_options_keep_their_written_letters_whatever_was_printed(tmp_path):
    rat = _rat(tmp_path)
    q = question_stats(rat, tally(rat, _sheets("m4", e=2)))[3]
    assert [o.letter for o in q.options] == list("ABCDE")
    assert q.options[4].share == 100 and q.options[4].text == "always"


def test_a_question_nobody_answered_has_no_share_and_no_flag(tmp_path):
    rat = _rat(tmp_path)
    q = question_stats(rat, tally(rat, _sheets("m1", blank=6)))[0]
    assert q.answered == 0 and q.correct_share is None and q.flag is None
    assert all(o.share is None for o in q.options)


def test_easy_is_above_90_and_hard_below_50_and_the_boundaries_have_no_flag(tmp_path):
    rat = _rat(tmp_path)
    flags = {}
    for right, wrong in ((91, 9), (90, 10), (50, 50), (49, 51)):
        q = question_stats(rat, tally(rat, _sheets("m2", b=right, a=wrong)))[1]
        flags[q.correct_share] = q.flag.key if q.flag else None
    assert flags == {91: "easy", 90: None, 50: None, 49: "hard"}


def test_flags_go_by_the_rounded_share_that_is_shown(tmp_path):
    rat = _rat(tmp_path)
    q = question_stats(rat, tally(rat, _sheets("m2", b=1809, a=191)))[1]    # 90.45 % -> 90 %
    assert q.correct_share == 90 and q.flag is None
    assert percent(1, 8) == 13 and percent(1, 200) == 1 and percent(0, 0) is None    # half up


def test_flags_explain_themselves():
    assert {f.key: f.explanation for f in FLAGS} == {
        "easy": "> 90 % answered correctly", "hard": "< 50 % answered correctly"}


def test_an_adjusted_question_counts_every_option_that_gives_the_point(tmp_path):
    data = json.loads(write_filled_rat(tmp_path).read_text())
    data["questions"][1]["accepted"] = ["a", "b"]           # m2: a also gives the point now
    data["questions"][2]["counts"] = False                  # m3 doesn't count
    rat = parse_rat(data)
    stats = question_stats(rat, tally(rat, _sheets("m2", a=3, b=5, c=2) + _sheets("m3", b=10)))
    m2, m3 = stats[1], stats[2]
    assert [o.correct for o in m2.options] == [True, True, False, False]
    assert m2.correct_share == 80
    assert m3.correct_share == 0 and m3.flag is None and not m3.counts


def test_only_the_irat_questions_are_counted(tmp_path):
    data = json.loads(write_filled_rat(tmp_path).read_text())
    data["rat"]["irat"]["questions"] = ["m1", "m2"]
    data["rat"]["trat"]["questions"] = ["m1", "m2", "m3"]
    rat = parse_rat(data)
    counts = tally(rat, [{"m1": "a", "m3": "a", "zz": "a"}, {"m1": "x"}])
    assert set(counts) == {"m1", "m2"} and counts["m1"]["a"] == 1
    assert [q.id for q in question_stats(rat, counts)] == ["m1", "m2"]
