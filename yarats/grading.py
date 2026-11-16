"""Grade iRAT answers: printed letters -> canonical options -> points.

A sheet's answers are given per printed position as "A".."E", "blank", or None
(None = still waiting for a TA). Decoding uses the sheet's entry in the answer key:
position p shows question key["questions"][p-1]["question_id"], and printed letter
L shows option key["questions"][p-1]["options"][index of L].
"""
from __future__ import annotations

from dataclasses import dataclass

from .layout import LETTERS
from .ratfile import Rat


@dataclass
class RowGrade:
    position: int
    question_id: str
    answer: str | None        # "A".."E", "blank" or None (pending)
    option_id: str | None     # canonical option chosen, if any
    correct: bool


@dataclass
class SheetGrade:
    rows: list[RowGrade]

    @property
    def points(self) -> int:
        return sum(r.correct for r in self.rows)

    @property
    def max_points(self) -> int:
        return len(self.rows)

    @property
    def pending(self) -> list[int]:
        return [r.position for r in self.rows if r.answer is None]


def decode(key_sheet: dict, position: int, letter: str) -> tuple[str, str]:
    """(question id, canonical option id) for a printed position and letter."""
    q = key_sheet["questions"][position - 1]
    return q["question_id"], q["options"][LETTERS.index(letter)]


def grade_sheet(rat: Rat, key_sheet: dict, answers: dict[int, str | None]) -> SheetGrade:
    rows = []
    for q in key_sheet["questions"]:
        pos, qid = q["position"], q["question_id"]
        answer = answers.get(pos)
        option = None
        if answer and answer in LETTERS[:len(q["options"])]:
            option = decode(key_sheet, pos, answer)[1]
        correct = option is not None and option == rat.questions[qid].correct
        rows.append(RowGrade(pos, qid, answer, option, correct))
    return SheetGrade(rows)
