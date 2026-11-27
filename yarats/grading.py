"""Grade iRAT answers: printed letters -> canonical options -> points.

A sheet's answers are given per printed position as "A".."E", "blank", or None
(None = still waiting for a TA). Decoding uses the sheet's entry in the answer key
(key.KeySheet.decode).

A question's scoring can be adjusted after the RAT (ratfile.Question.points_for):
more than one option may give the point, and a question may not count at all,
which leaves it out of the points and the maximum alike.
"""
from __future__ import annotations

from dataclasses import dataclass

from .key import KeySheet
from .ratfile import Rat


@dataclass
class RowGrade:
    position: int
    question_id: str
    answer: str | None        # "A".."E", "blank" or None (pending)
    option_id: str | None     # canonical option chosen, if any
    correct: bool             # gives the point
    counts: bool = True       # False: the question doesn't count (left out of points and max)


@dataclass
class SheetGrade:
    rows: list[RowGrade]

    @property
    def points(self) -> int:
        return sum(r.correct for r in self.rows if r.counts)

    @property
    def max_points(self) -> int:
        return sum(r.counts for r in self.rows)

    @property
    def pending(self) -> list[int]:
        return [r.position for r in self.rows if r.answer is None]


def grade_sheet(rat: Rat, sheet: KeySheet, answers: dict[int, str | None]) -> SheetGrade:
    rows = []
    for q in sheet.questions:
        pos, qid = q.position, q.question_id
        answer = answers.get(pos)
        option = None
        if answer and answer in sheet.letters(pos):
            option = sheet.decode(pos, answer)[1]
        question = rat.questions[qid]
        correct = option is not None and option in question.points_for
        rows.append(RowGrade(pos, qid, answer, option, correct, question.counts))
    return SheetGrade(rows)
