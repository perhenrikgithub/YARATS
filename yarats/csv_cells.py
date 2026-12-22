"""CSV cells that a spreadsheet reads as text, never as a formula (every CSV made for people)."""
from __future__ import annotations

import re

_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_FORMULA = ("=", "+", "-", "@", "\t", "\r")      # what a spreadsheet may take as a formula


def csv_cell(value):
    """A cell as a spreadsheet will read it as text: text starting with = + - @ or a tab
    or carriage return gets a leading ' so that Excel or Sheets don't run it as a
    formula (a student called "=HYPERLINK(...)"). Numbers stay as they are."""
    if isinstance(value, str) and value[:1] in _FORMULA and not _NUMBER.fullmatch(value):
        return "'" + value
    return value
