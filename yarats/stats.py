"""How a class answered each iRAT question: for every option, the share of the students
who answered the question that chose it, and whether the question was easy or hard.

What counts:
    sheets     only finished ones (read, reviewed and accepted, or entered by hand);
               the results page says how many ("94 of 98 sheets finished")
    blanks     left out altogether: a question's shares are of the students who chose
               an option on it (`answered`), so they add up to about 100 %
    options    by their id, the option as written, never by the letter printed on a
               student's sheet (shuffled per sheet). Shown with the letter of the
               written order: A is the first option written, as on the team sheet by
               default and in the editor

Shares are whole percents, rounded half up, and the flags are decided on the number
shown, so a question shown as 90 % is never flagged "> 90 %". A question whose scoring
was adjusted counts every option that gives the point as correct; a question that
doesn't count has no flag.

FLAGS holds the thresholds and the words that explain them (the badges' hover text);
change them there.

Used by the results page and every export (yarats.report), from finished sheets
(yarats.web.stats) or from the counts kept when a course is archived.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .layout import LETTERS
from .ratfile import Question, Rat

Counts = dict[str, dict[str, int]]          # question id -> option id -> students who chose it


@dataclass(frozen=True)
class Flag:
    key: str                                # "easy", "hard"
    label: str                              # on the badge
    above: int | None = None                # flagged when the correct share is above this (%)
    below: int | None = None                # ... or below this

    def applies(self, share: int) -> bool:
        return ((self.above is not None and share > self.above)
                or (self.below is not None and share < self.below))

    @property
    def explanation(self) -> str:
        """What the flag means, for its hover text: "> 90 % answered correctly"."""
        if self.above is not None:
            return f"> {self.above} % answered correctly"
        return f"< {self.below} % answered correctly"


FLAGS = (Flag("easy", "Easy", above=90), Flag("hard", "Hard", below=50))


@dataclass
class OptionStats:
    id: str
    letter: str                             # A = the first option written
    text: str
    count: int
    share: int | None                       # whole percent of those who answered; None: nobody did
    correct: bool                           # gives the point


@dataclass
class QuestionStats:
    number: int                             # 1, 2, ... in the iRAT's written order
    question: Question
    answered: int                           # students who chose an option
    options: list[OptionStats]
    correct_share: int | None               # whole percent; None: nobody answered
    flag: Flag | None

    @property
    def id(self) -> str:
        return self.question.id

    @property
    def counts(self) -> bool:
        """False: the question doesn't count (its scoring was adjusted)."""
        return self.question.counts

    @property
    def most_chosen_wrong(self) -> OptionStats | None:
        """The wrong option chosen most (the first written on a tie); None if nobody chose one."""
        wrong = [o for o in self.options if not o.correct and o.count]
        return max(wrong, key=lambda o: o.count) if wrong else None


def percent(count: int, total: int) -> int | None:
    """`count` of `total` as a whole percent, rounded half up; None for a total of 0."""
    return (200 * count + total) // (2 * total) if total else None


def tally(rat: Rat, chosen: Iterable[Mapping[str, str | None]]) -> Counts:
    """Count the options chosen. `chosen` has one mapping per finished sheet: question id ->
    the option id chosen (None or missing: blank). Every iRAT question gets an entry,
    every option a count (0 included); an option id the RAT doesn't know is ignored."""
    counts = {qid: {o.id: 0 for o in rat.questions[qid].options} for qid in rat.irat_questions}
    for sheet in chosen:
        for qid, option in sheet.items():
            if option is not None and option in counts.get(qid, {}):
                counts[qid][option] += 1
    return counts


def question_stats(rat: Rat, counts: Mapping[str, Mapping[str, int]],
                   flags: tuple[Flag, ...] = FLAGS) -> list[QuestionStats]:
    """Every iRAT question in written order, with its options' counts and shares, its
    correct share and its flag (the first of `flags` that applies)."""
    out = []
    for number, qid in enumerate(rat.irat_questions, 1):
        q = rat.questions[qid]
        mine = counts.get(qid, {})
        answered = sum(mine.get(o.id, 0) for o in q.options)
        right = q.points_for
        options = [OptionStats(o.id, LETTERS[i], o.text, mine.get(o.id, 0),
                               percent(mine.get(o.id, 0), answered), o.id in right)
                   for i, o in enumerate(q.options)]
        share = percent(sum(o.count for o in options if o.correct), answered)
        flag = (next((f for f in flags if f.applies(share)), None)
                if share is not None and q.counts else None)
        out.append(QuestionStats(number, q, answered, options, share, flag))
    return out
