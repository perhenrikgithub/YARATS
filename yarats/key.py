"""The answer key (format "yarats/key-v1"): what was printed on each sheet.

Written by build_sheets next to the PDF, read by the scanner and for grading.
Per sheet: its id (and QR text), the student, the random seed, and per printed
position the question shown and its options in printed order. Position p shows
question `questions[p-1].question_id`; printed letter L is option
`questions[p-1].options[LETTERS.index(L)]`.

    {"format": "yarats/key-v1", "rat_id": "...", "layout": "v2",
     "sheets": [{"sheet_id": "7K3F9QX2M", "qr": "Y1:7K3F9QX2M",
                 "student": {"id", "name", "student_no", "team"}, "seed": 123,
                 "questions": [{"position": 1, "question_id": "q4", "options": ["b", "a", "c", "d"]}]}]}

Keys written before the format field existed load too; without "layout" they are v1.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .layout import LETTERS
from .ratfile import RatFileError, Student

FORMAT = "yarats/key-v1"


@dataclass
class KeyQuestion:
    position: int                 # printed position, 1-based
    question_id: str
    options: list[str]            # option ids in printed order (A, B, ...)


@dataclass
class KeySheet:
    sheet_id: str
    qr: str
    student: Student
    seed: int
    questions: list[KeyQuestion]

    @property
    def option_counts(self) -> list[int]:
        return [len(q.options) for q in self.questions]

    def letters(self, position: int) -> str:
        """The printed letters of one row, e.g. "ABCD"."""
        return LETTERS[:len(self.questions[position - 1].options)]

    def decode(self, position: int, letter: str) -> tuple[str, str]:
        """(question id, canonical option id) for a printed position and letter."""
        q = self.questions[position - 1]
        return q.question_id, q.options[LETTERS.index(letter)]

    def to_dict(self) -> dict:
        st = self.student
        return {"sheet_id": self.sheet_id, "qr": self.qr,
                "student": {"id": st.id, "name": st.name, "student_no": st.student_no, "team": st.team},
                "seed": self.seed,
                "questions": [{"position": q.position, "question_id": q.question_id, "options": q.options}
                              for q in self.questions]}

    @classmethod
    def from_dict(cls, d: dict) -> KeySheet:
        st = d["student"]
        team = st.get("team")
        return cls(d["sheet_id"], d.get("qr", ""),
                   Student(st["id"], st["name"], str(st["student_no"]), None if team is None else str(team)),
                   d.get("seed", 0),
                   [KeyQuestion(q["position"], q["question_id"], list(q["options"])) for q in d["questions"]])


@dataclass
class AnswerKey:
    rat_id: str
    layout: str = "v1"
    sheets: list[KeySheet] = field(default_factory=list)

    def __post_init__(self):
        self.by_id = {s.sheet_id: s for s in self.sheets}
        if len(self.by_id) != len(self.sheets):
            raise RatFileError("answer key: duplicate sheet ids")

    def get(self, sheet_id: str) -> KeySheet | None:
        return self.by_id.get(sheet_id)

    def to_dict(self) -> dict:
        return {"format": FORMAT, "rat_id": self.rat_id, "layout": self.layout,
                "sheets": [s.to_dict() for s in self.sheets]}

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def from_dict(cls, d: dict) -> AnswerKey:
        fmt = d.get("format", FORMAT)
        if fmt != FORMAT:
            raise RatFileError(f"answer key: format must be {FORMAT!r}, got {fmt!r}")
        return cls(d["rat_id"], d.get("layout", "v1"), [KeySheet.from_dict(s) for s in d["sheets"]])

    @classmethod
    def load(cls, path: str | Path) -> AnswerKey:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
