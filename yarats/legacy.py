"""RATs in Frank's legacy format (.txt files), converted to the Markdown format (ratmd.py).

Frank's legacy format, a .txt (often in a .zip with a figures/ folder of PDF figures):

    ---
    title: "RAT 4: State Machines"
    ---

    #

    What is the difference between normal states and pseudostates?

    ![](figures/stm-1.pdf)

    {1} true: Pseudo states are transient, i.e., the state machine does not wait in them.
    {2} fake: Pseudo states are only seldomly used.
    {3} fake: ...

- A front matter between `---` lines with `title:` (and perhaps `date:`).
- A line with only `#` starts a question.
- `{n} true: text` is the correct option, `{n} fake: text` a wrong one (the number
  doesn't matter, and is often repeated). A line after an option that isn't one
  continues it.
- `![](file)` is the question's figure; a PDF figure is turned into a PNG on import.
- A little LaTeX in the text: `\\textbf{..}` becomes **bold**, `\\emph{..}` and
  `\\textit{..}` *italic*, `\\texttt{..}` `code`; `$...$` math stays as it is.
"""
from __future__ import annotations

import re

from .ratmd import IMAGE, to_markdown, trim

# No two neighbouring parts of a pattern may match the same characters (as in \s*\d*\s* or
# .*?\s*$): on a long line of spaces that takes quadratic time, and stops the whole site.
OPTION = re.compile(r"^\s*\{\s*(?:\d+\s*)?\}\s*(true|fake|false|correct|wrong)\s*:\s?(.*)$", re.I)
QUESTION = re.compile(r"^#\s*$")
FRONT = re.compile(r"^---\s*$")
FIELD = re.compile(r"^([A-Za-z]+)\s*:(.*)$")
TITLE = re.compile(r"^\s*RAT\s*(\d+)\s*(?:[:·.\-–—]\s*)?(.*)$", re.I)
LATEX = [(re.compile(r"\\textbf\{([^{}]*)\}"), r"**\1**"),
         (re.compile(r"\\(?:emph|textit)\{([^{}]*)\}"), r"*\1*"),
         (re.compile(r"\\texttt\{([^{}]*)\}"), r"`\1`")]


def is_legacy(text: str) -> bool:
    """Whether a text file is in Frank's legacy format: it has `{n} true:` / `{n} fake:` options."""
    return any(OPTION.match(line) for line in text.splitlines())


def _latex(text: str) -> str:
    for pattern, repl in LATEX:
        text = pattern.sub(repl, text)
    return text


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value


def convert(text: str) -> str:
    """Frank's legacy format as Markdown (ratmd.from_markdown reads it, and says what it
    doesn't understand)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    fields: dict[str, str] = {}
    if lines and FRONT.match(lines[0]):
        end = next((i for i in range(1, len(lines)) if FRONT.match(lines[i])), None)
        if end is not None:
            for line in lines[1:end]:
                m = FIELD.match(line)
                if m:
                    fields[m.group(1).lower()] = _unquote(m.group(2).strip())
            lines = lines[end + 1:]
    title = fields.get("title", "")
    m = TITLE.match(title)
    number, topic = (int(m.group(1)), m.group(2).strip()) if m else (None, title.strip())

    blocks: list[list[str]] = []
    for line in lines:
        if QUESTION.match(line):
            blocks.append([])
        elif blocks:
            blocks[-1].append(line)
    questions = [q for q in (_question(b) for b in blocks) if q]
    date = fields.get("date", "")
    return to_markdown(number, topic, date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else None, questions)


def _question(lines: list[str]) -> dict | None:
    text, options, image, correct = [], [], None, None
    for line in lines:
        m = OPTION.match(line)
        if m:
            oid = chr(ord("a") + len(options))
            options.append({"id": oid, "lines": [_latex(m.group(2).strip())]})
            if m.group(1).lower() in ("true", "correct") and correct is None:
                correct = oid
        elif options:
            if line.strip():                                # continues the option above
                options[-1]["lines"].append(_latex(line.strip()))
        elif IMAGE.match(line) and image is None:
            image = IMAGE.match(line).group(1)
        else:
            text.append(_latex(line.rstrip()))
    text = trim(text)
    if not text and not options:
        return None
    options = [{"id": o["id"], "text": "\n".join(o["lines"])} for o in options]
    return {"text": "\n".join(text), "options": options, "correct": correct, "image": image, "note": ""}
