"""The tRAT: one team sheet per team, the team's scratchcard, and its score.

A team sheet prints the tRAT's questions (rat.trat_questions, in that order) with
the options shuffled for that team (its own seed), a QR code with the team's link
and, under it, a short code to type when a camera can't read the QR code. The
phone shows the same letters as the sheet. A team may get more sheets with the
same questions and letters, without the QR code (`extra`), to share two and two.

A team scratches on its phone; the server keeps the scratches (yarats/web). The
score is computed from them, never stored: per question, the point if the team's
first scratch (voided ones left out) gives it, so a scoring adjustment after the
tRAT (`accepted`, `counts`) applies to the scratchcards too ("first_attempt", as on
the paper cards).

    \\documentclass[11pt]{article}\\usepackage{yarats-trat}   (latex/yarats-trat.sty)
"""
from __future__ import annotations

import random
import secrets
from collections.abc import Iterator
from dataclasses import dataclass

from .build_sheets import SHEET_DONE_TEX, render_sheet
from .key import KeyQuestion, KeySheet
from .latex_text import plain, to_latex
from .layout import LETTERS
from .ratfile import Rat
from .sheet_ids import display

SCORING = "first_attempt"


@dataclass
class TeamCard:
    """What one team's sheet shows: per number on the sheet, its question and the
    option ids in printed order (A, B, ...)."""
    team: str
    seed: int
    questions: list[KeyQuestion]

    def letters(self, position: int) -> str:
        return LETTERS[:len(self.questions[position - 1].options)]

    def option(self, position: int, letter: str) -> str:
        """The option id a letter stands for on this card."""
        q = self.questions[position - 1]
        return q.options[LETTERS.index(letter)]

    def winning(self, rat: Rat, position: int) -> set[str]:
        """The letters that give the point (more than one after a scoring adjustment)."""
        q = self.questions[position - 1]
        give = rat.questions[q.question_id].points_for
        return {LETTERS[i] for i, oid in enumerate(q.options) if oid in give}


def plan_card(rat: Rat, team: str, seed: int | None = None) -> TeamCard:
    """The tRAT's questions in order, each one's options shuffled for this team."""
    seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(seed)
    questions = []
    for pos, qid in enumerate(rat.trat_questions, start=1):
        opts = [o.id for o in rat.questions[qid].options]
        rng.shuffle(opts)
        questions.append(KeyQuestion(pos, qid, opts))
    return TeamCard(team, seed, questions)


@dataclass
class CardRow:
    position: int
    question_id: str
    scratched: list[str]        # letters, in the order scratched (voided ones left out)
    found: bool                 # a scratch gave the point (the team may stop)
    first_right: bool           # the first scratch gave it: the point
    counts: bool = True


@dataclass
class CardGrade:
    rows: list[CardRow]

    @property
    def points(self) -> int:
        return sum(r.first_right for r in self.rows if r.counts)

    @property
    def max_points(self) -> int:
        return sum(r.counts for r in self.rows)


def grade_card(rat: Rat, card: TeamCard, scratched: dict[int, list[str]]) -> CardGrade:
    """`scratched`: per position, the letters scratched in order (not voided)."""
    if rat.trat_scoring != SCORING:
        raise ValueError(f"tRAT scoring {rat.trat_scoring!r} is not supported (only {SCORING!r})")
    rows = []
    for q in card.questions:
        letters = scratched.get(q.position, [])
        win = card.winning(rat, q.position)
        rows.append(CardRow(q.position, q.question_id, letters, any(x in win for x in letters),
                            bool(letters) and letters[0] in win, rat.questions[q.question_id].counts))
    return CardGrade(rows)


# ---- the printed team sheets -----------------------------------------------------------
def render_card(rat: Rat, card: TeamCard, url: str, code: str, where: str, extra: int = 0) -> str:
    """card_parts as one text."""
    return "".join(card_parts(rat, card, url, code, where, extra))


def card_parts(rat: Rat, card: TeamCard, url: str, code: str, where: str, extra: int = 0) -> Iterator[str]:
    """One team's sheet, and `extra` sheets with its questions only. `url` goes in the
    QR code; `where` is the address to type the code at (shown under the QR code), e.g.
    "yarats.example.no/t". Without a `code` (a preview), the sheet says PREVIEW there."""
    head = (f"rat={{{to_latex(rat.title)}}}, date={{{to_latex(rat.date or '')}}}, "
            f"team={{{to_latex(card.team)}}}")
    body = _questions(rat, card)
    shown = display(code) if code else "PREVIEW"
    sheet = [r"\begin{tratsheet}[", f"  {head},",
             f"  url={{{plain(url)}}}, code={{{shown}}}, where={{{to_latex(where)}}}]",
             *body, r"\end{tratsheet}"]
    yield "\n".join(sheet)
    copy = "\n\n" + "\n".join([f"\\begin{{tratcopy}}[{head}]", *body, r"\end{tratcopy}"])
    for _ in range(extra):
        yield copy


def _questions(rat: Rat, card: TeamCard) -> list[str]:
    lines = []
    for q in card.questions:
        question = rat.questions[q.question_id]
        by_id = {o.id: o for o in question.options}
        image = f"[\\iratimage{{{plain(question.image)}}}]" if question.image else ""
        lines.append(f"  \\begin{{tratquestion}}{image}{{{to_latex(question.stem)}}}")
        for oid in q.options:
            lines.append(f"    \\opt{{{to_latex(by_id[oid].text)}}}")
        lines.append(r"  \end{tratquestion}")
    return lines


def cards_parts(rat: Rat, cards: list[tuple[TeamCard, str, str, int]], where: str,
                sheets: list[KeySheet] = ()) -> Iterator[str]:
    """One LaTeX document, piece by piece: team by team, the team's sheet and its extra sheets
    ((card, url, code, extra) in `cards`) and then its students' iRAT sheets (`sheets`,
    in team order), so a stack is ready to hand to a team. Sheets of a team without a
    card stay in their place; cards of a team without sheets come last."""
    by_team = {card.team: (card, url, code, extra) for card, url, code, extra in cards}
    done = "\n" + SHEET_DONE_TEX + "\n\n"
    yield "\\documentclass[11pt]{article}\n\\usepackage{yarats-trat}\n\\begin{document}\n\n"
    for s in sheets:
        if s.student.team in by_team:
            card, url, code, extra = by_team.pop(s.student.team)
            yield from card_parts(rat, card, url, code, where, extra)
            yield done
        yield render_sheet(rat, s) + done
    for card, url, code, extra in by_team.values():
        yield from card_parts(rat, card, url, code, where, extra)
        yield done
    yield "\\end{document}\n"
