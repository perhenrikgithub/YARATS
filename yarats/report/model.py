"""What an export holds and how it shows it.

Options are what the lecturer picks on the results page's Export form; Report is the
RAT's title, how many sheets were counted, the questions picked (stats.QuestionStats)
and where the questions' images are. Every format (tables, latex, powerpoint) takes a
Report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..stats import OptionStats, QuestionStats

PICKS = ("all", "hard", "easy", "chosen")             # which questions
ANSWERS = ("reveal", "marked", "hidden")              # the answer: on a second slide, at once, not at all
STAGES = ("question", "chart", "answer")             # a slide: the question alone, the chart, with the answer
NUMBERS = ("percent", "count", "both", "none")        # the label on each bar
ASPECTS = ("16:9", "4:3")


@dataclass
class Options:
    questions: str = "all"
    chosen: tuple[str, ...] = ()                       # question ids, with questions="chosen"
    answer: str = "reveal"
    text: bool = True                                  # the question and its options on the slide
    numbers: str = "percent"
    aspect: str = "16:9"

    def __post_init__(self):
        for value, allowed in ((self.questions, PICKS), (self.answer, ANSWERS), (self.numbers, NUMBERS),
                               (self.aspect, ASPECTS)):
            if value not in allowed:
                raise ValueError(f"{value!r} isn't one of {', '.join(allowed)}")

    def label(self, o: OptionStats) -> str:
        """The number beside an option's bar: "41 %", "38", "41 % (38)" or ""."""
        if self.numbers == "none" or o.share is None:
            return ""
        return {"percent": f"{o.share} %", "count": str(o.count),
                "both": f"{o.share} % ({o.count})"}[self.numbers]

    @property
    def stages(self) -> tuple[str, ...]:
        """Per question, the slides to make (STAGES). Revealed: the question alone, then the
        chart with the answer, since the chart alone would give the answer away (a class
        mostly picks the right option); with the chart only, just the second. Marked: the
        chart with the answer. Hidden: the chart without it."""
        if self.answer == "reveal":
            return ("question", "answer") if self.text else ("answer",)
        return {"marked": ("answer",), "hidden": ("chart",)}[self.answer]


@dataclass
class Report:
    title: str                                         # the RAT's title
    questions: list[QuestionStats]                     # those picked, in written order
    finished: int                                      # sheets counted
    options: Options = field(default_factory=Options)
    images: Path | None = None                         # the questions' images (data/images/<rat id>)

    def image(self, q: QuestionStats) -> Path | None:
        """The question's image file, if it has one that is there."""
        if not q.question.image or self.images is None:
            return None
        path = self.images / q.question.image
        return path if path.is_file() else None

    @property
    def subtitle(self) -> str:
        return f"Individual RAT · {self.finished} sheet{'s' if self.finished != 1 else ''}"


def pick(questions: list[QuestionStats], options: Options) -> list[QuestionStats]:
    """The questions an export shows: all, those flagged hard or easy, or those chosen."""
    if options.questions == "all":
        return list(questions)
    if options.questions == "chosen":
        return [q for q in questions if q.id in options.chosen]
    return [q for q in questions if q.flag and q.flag.key == options.questions]


_MARKUP = re.compile(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*"       # ***bold italic***
                     r"|\*\*(?=\S)(.+?)(?<=\S)\*\*"            # **bold**
                     r"|\*(?=[^\s*])(.+?)(?<=[^\s*])\*"          # *italic*
                     r"|`([^`]+)`", re.S)                  # `code`


def plain_text(text: str) -> str:
    """The text without its Markdown marks (**bold**, *italic*, `code`), for places that
    show plain text (PowerPoint's text boxes). Formulas stay as written."""
    out = _MARKUP.sub(lambda m: next(g for g in m.groups() if g is not None), text or "")
    return out.replace("\\*", "*").replace("\\`", "`").replace("\\$", "$")
