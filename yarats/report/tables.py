"""A Report as data: CSV rows (one per option: long format, for a spreadsheet or a
plotting tool) and JSON."""
from __future__ import annotations

from .model import Report

HEADER = ["rat", "question", "option", "option_text", "correct", "count", "share_percent", "answered", "flag"]


def rows(report: Report) -> list[list]:
    """The header, then one row per option of every question in the report."""
    out = [list(HEADER)]
    for q in report.questions:
        for o in q.options:
            out.append([report.title, q.number, o.letter, o.text, int(o.correct), o.count,
                        "" if o.share is None else o.share, q.answered, q.flag.key if q.flag else ""])
    return out


def to_json(report: Report) -> dict:
    return {"format": "yarats/results-export-v1", "rat": report.title, "finished_sheets": report.finished,
            "note": "Shares are whole percents of those who answered the question; blanks are left out.",
            "questions": [{
                "number": q.number, "id": q.id, "text": q.question.stem, "tags": q.question.tags,
                "answered": q.answered, "correct_percent": q.correct_share, "counts": q.counts,
                "flag": ({"key": q.flag.key, "meaning": q.flag.explanation} if q.flag else None),
                "options": [{"letter": o.letter, "id": o.id, "text": o.text, "correct": o.correct,
                             "count": o.count, "percent": o.share} for o in q.options]}
                for q in report.questions]}
