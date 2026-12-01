"""The tRAT's library side (yarats/trat.py): a team's card and its score."""
from yarats.ratfile import load_rat
from yarats.trat import grade_card, plan_card

from .conftest import EXAMPLES

RAT = EXAMPLES / "test_example.json"


# ---- the card and its score (the library) --------------------------------------------
def test_a_card_shuffles_options_per_team_and_keeps_the_question_order():
    rat = load_rat(RAT)
    a, b = plan_card(rat, "1", seed=1), plan_card(rat, "2", seed=2)
    assert [q.question_id for q in a.questions] == rat.trat_questions == [q.question_id for q in b.questions]
    assert [q.options for q in a.questions] != [q.options for q in b.questions]
    assert plan_card(rat, "1", seed=1).questions == a.questions                  # same seed, same card
    assert a.option(1, next(iter(a.winning(rat, 1)))) == rat.questions["q01"].correct


def test_only_the_first_scratch_gives_the_point():
    rat = load_rat(RAT)
    card = plan_card(rat, "1", seed=7)
    right = {q.position: next(iter(card.winning(rat, q.position))) for q in card.questions}
    wrong = {p: next(x for x in card.letters(p) if x != right[p]) for p in right}
    g = grade_card(rat, card, {1: [right[1]], 2: [wrong[2], right[2]], 3: [wrong[3]]})
    assert (g.points, g.max_points) == (1, 10)
    assert [(r.found, r.first_right) for r in g.rows[:4]] == [(True, True), (True, False), (False, False),
                                                              (False, False)]
    rat.questions["q02"].accepted = [card.option(2, wrong[2]), rat.questions["q02"].correct]  # adjusted later
    rat.questions["q01"].counts = False
    g = grade_card(rat, card, {1: [right[1]], 2: [wrong[2], right[2]]})
    assert (g.points, g.max_points) == (1, 9)
