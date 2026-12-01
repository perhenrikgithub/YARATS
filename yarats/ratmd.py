"""RATs as Markdown: reading a .md file into the editor's shape, and writing one back.

    # RAT 4 · Transport layer
    date: 2027-02-10

    ## 1
    Which layer is responsible for end-to-end delivery between processes?

    ![](figures/layers.png)

    - [ ] Network layer
    - [x] Transport layer
    - [ ] Link layer

    > A note for the staff: never printed.

- `# RAT <number> · <topic>` first; `date: YYYY-MM-DD` below it (optional).
- `##` starts a question; what follows it on the line is ignored (the order counts).
- The question's text is its lines up to the options, line breaks kept. Math and
  **bold**, *italic*, `code` as in the editor.
- Options are a task list, `- [x]` for the correct one and `- [ ]` for the others.
  A line indented by two or more spaces continues the option above it.
- Lines starting with `>` are the question's note.
- One image per question: `![](file)` on a line of its own. It is printed as wide as
  the column (a `{width=…}` after it is ignored).
- `<!-- ... -->` is a comment. A text line that would read as something else starts
  with a backslash: `\\# not a heading`, `\\- [x] not an option`, `\\> not a note`.

Anything not understood is reported with its line number and the rest is read.
The scoring adjustments made after a RAT (accepted options, questions that don't
count) are not part of the file. Help page: /help/markdown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ratfile import MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS

MAX_TEXT = 5000
DEFAULT_OPTIONS = 4

TITLE = re.compile(r"^#(?!#)\s*(.*?)\s*#*\s*$")
QUESTION = re.compile(r"^##(?!#)")
OPTION = re.compile(r"^ {0,3}-\s+\[([ xX])\](?:\s(.*))?$")
NOTE = re.compile(r"^ {0,3}>\s?(.*)$")
IMAGE = re.compile(r"^\s*!\[[^\]]*\]\(\s*<?([^)<>\s]+)>?\s*\)\s*(?:\{[^}]*\})?\s*$")
FIELD = re.compile(r"^([A-Za-z]+)\s*:\s*(.*?)\s*$")
ESCAPED = re.compile(r"^\\(?=\\*\s*[#>!-])")          # one backslash off: \# -> #, \\# -> \#
NEEDS_ESCAPE = re.compile(r"^\s*(#|>|-\s+\[[ xX]\]|!\[)")


class MarkdownError(ValueError):
    """The file can't become a RAT at all (no questions, not text)."""


@dataclass
class Imported:
    number: int | None
    topic: str
    date: str
    questions: list[dict]                 # the editor's shape; `image` is the name in the file
    warnings: list[str] = field(default_factory=list)


def title_of(number: int | None, topic: str) -> str:
    """"RAT 4 · Transport layer", "RAT 4", or the topic alone without a number."""
    head = f"RAT {number}" if number else ""
    return " · ".join(p for p in (head, topic.strip()) if p) or "Untitled RAT"


def split_title(title: str) -> tuple[int | None, str]:
    """"RAT 3 · Transport layer" -> (3, "Transport layer"); a title without a number is the topic."""
    m = re.match(r"\s*RAT\s*(\d+)\s*(?:[·:\-–—]\s*)?(.*)$", title or "", re.I | re.S)
    if m:
        return int(m.group(1)), m.group(2).strip()
    title = (title or "").strip()
    return None, "" if title == "Untitled RAT" else title


# ---- reading ----------------------------------------------------------------------------
def _uncomment(text: str) -> str:
    """<!-- comments --> out, keeping the line count for the line numbers in warnings."""
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def _trim(lines: list[str]) -> str:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(line.rstrip() for line in lines)


def _cut(text: str, what: str, warn) -> str:
    if len(text) > MAX_TEXT:
        warn(f"{what} is longer than {MAX_TEXT} characters: cut")
        return text[:MAX_TEXT]
    return text


def from_markdown(text: str) -> Imported:
    text = _uncomment(text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n"))
    warnings: list[str] = []
    number, topic, date = None, "", ""
    blocks: list[tuple[int, list[tuple[int, str]]]] = []      # (line of ##, [(line no, line)])
    seen_title = False
    for no, line in enumerate(text.split("\n"), 1):
        if QUESTION.match(line):
            blocks.append((no, []))
        elif blocks:
            blocks[-1][1].append((no, line))
        elif not line.strip():
            continue
        elif (m := TITLE.match(line)) and not seen_title:
            number, topic = split_title(m.group(1))
            seen_title = True
        elif (m := FIELD.match(line)) and m.group(1).lower() == "date":
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", m.group(2)):
                date = m.group(2)
            else:
                warnings.append(f"Line {no}: the date must be YYYY-MM-DD, so it is left out")
        else:
            warnings.append(f"Line {no}: not understood before the first question (## starts one), "
                            "so it is ignored")
    if not blocks:
        raise MarkdownError("No questions found. Each question starts with a line beginning with ##.")
    if len(blocks) > MAX_QUESTIONS:
        warnings.append(f"{len(blocks)} questions: a RAT has at most {MAX_QUESTIONS}, "
                        "so the rest are left out")
        blocks = blocks[:MAX_QUESTIONS]
    questions = [_question(i, start, lines, warnings) for i, (start, lines) in enumerate(blocks, 1)]
    return Imported(number, topic, date, questions, warnings)


def _question(n: int, start: int, lines: list[tuple[int, str]], warnings: list[str]) -> dict:
    def warn(msg: str, no: int | None = None) -> None:
        warnings.append(f"Question {n}{f' (line {no})' if no else ''}: {msg}")

    text: list[str] = []
    note: list[str] = []
    options: list[tuple[bool, list[str]]] = []
    image = None
    for no, line in lines:
        if (m := NOTE.match(line)):
            note.append(m.group(1).rstrip())
        elif (m := OPTION.match(line)):
            options.append((m.group(1) != " ", [(m.group(2) or "").strip()]))
        elif not options:
            if (m := IMAGE.match(line)):
                if image:
                    warn("only one image per question, so the others are left out", no)
                    continue
                image = m.group(1)
            else:
                text.append(ESCAPED.sub("", line))
        elif not line.strip():
            continue
        elif line.startswith("  "):
            options[-1][1].append(ESCAPED.sub("", line.strip()))
        else:
            warn("text after the options is ignored (indent it to continue the option above)", no)

    if not options:
        warn("no options (lines like “- [ ] …”), so empty ones are added", start)
        options = [(False, [""]) for _ in range(DEFAULT_OPTIONS)]
    if len(options) > MAX_OPTIONS:
        warn(f"{len(options)} options: at most {MAX_OPTIONS}, so the rest are left out", start)
        options = options[:MAX_OPTIONS]
    while len(options) < MIN_OPTIONS:
        warn(f"fewer than {MIN_OPTIONS} options, so an empty one is added", start)
        options.append((False, [""]))
    marked = [i for i, (x, _) in enumerate(options) if x]
    if len(marked) > 1:
        warn(f"{len(marked)} options marked [x]: the first is the correct one", start)
    ids = [chr(ord("a") + i) for i in range(len(options))]
    return {
        "id": f"q{n:02d}",
        "text": _cut(_trim(text), f"Question {n}: the text", warnings.append),
        "note": _cut(_trim(note), f"Question {n}: the note", warnings.append),
        "correct": ids[marked[0]] if marked else None,
        "options": [{"id": i, "text": _cut("\n".join(t).strip(), f"Question {n}: option {i.upper()}",
                                           warnings.append)} for i, (_, t) in zip(ids, options)],
        "image": image,
    }


# ---- writing ----------------------------------------------------------------------------
def _escape(line: str) -> str:
    return "\\" + line if NEEDS_ESCAPE.match(line) or ESCAPED.match(line) else line


def to_markdown(number: int | None, topic: str, date: str | None, questions: list[dict],
                image_path=lambda name: name) -> str:
    """The editor's shape as Markdown; `image_path(name)` is how an image is referred to."""
    out = [f"# {title_of(number, topic)}"]
    if date:
        out.append(f"date: {date}")
    for n, q in enumerate(questions, 1):
        out += ["", f"## {n}"]
        out += [_escape(line) for line in (q.get("text") or "").split("\n")]
        if q.get("image"):
            out += ["", f"![]({image_path(q['image'])})"]
        out.append("")
        for o in q["options"]:
            first, *rest = (o.get("text") or "").split("\n")
            out.append(f"- [{'x' if o['id'] == q.get('correct') else ' '}] {first}".rstrip())
            out += [f"    {_escape(line.strip())}" for line in rest if line.strip()]
        if (q.get("note") or "").strip():
            out.append("")
            out += [f"> {line}".rstrip() for line in q["note"].split("\n")]
    return "\n".join(out) + "\n"


def template(number: int | None, course: str = "") -> str:
    """A starting point for writing a RAT in a text editor: the syntax in comments, two questions."""
    return f"""<!--
  {course + ": " if course else ""}a RAT to fill in and import (Import .md on the course page).
  Comments like this one are ignored. The whole syntax: /help/markdown in the site.

  - The first line is the title: RAT <number> · <topic>. date: is optional.
  - ## starts a question; the order doesn't matter, every sheet is shuffled.
  - Options: - [x] is the correct one, - [ ] the others; 2 to 5 of them.
  - > lines are a note for the staff, never printed.
  - Math: $x^2$. **bold**, *italic*, `code`. An image: ![](file.png) on its own line,
    imported together with the .md (or both in a .zip).
-->
# {title_of(number, "Topic")}
date: YYYY-MM-DD

## 1
The first question?

- [x] The correct option
- [ ] A wrong option
- [ ] A wrong option
- [ ] A wrong option

> Why the answer is right, a source, ...

## 2
The second question, with math: if $R = 2$, then $R^2$ is

- [ ] $2$
- [x] $4$
- [ ] $8$
"""
