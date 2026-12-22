"""RATs as Markdown: reading a .md file into the editor's shape, and writing one back.

    name: Transport layer
    date: 2027-02-10
    rat_number: 4
    ---
    ## Which layer is responsible for end-to-end delivery between processes?

    ![](figures/layers.png)

    - [ ] Network layer
    - [x] Transport layer
    - [ ] Link layer

    > A note for the staff: never printed.

- The top part, up to `---`: `name:` (the topic), `date: YYYY-MM-DD`,
  `rat_number:` and `team_rat: no`, each optional. Without a number (or with one the
  course has already) the RAT gets the next free one. `team_rat: no`: the RAT has no
  tRAT (the same as every question marked `{iRAT only}`). A `---` before them is fine
  too (YAML front matter).
- `## ` starts a question, and the rest of the line is its text. Lines below it, up to
  the options, continue the text (line breaks kept). Questions aren't numbered: the
  order counts. Math and **bold**, *italic*, `code` as in the editor.
- A question is on the iRAT and the tRAT, unless its `##` line ends with
  `{iRAT only}` or `{tRAT only}`.
- Options are a task list, `- [x]` for the correct one and `- [ ]` for the others.
  A line indented by two or more spaces continues the option above it.
- Lines starting with `>` are the question's note.
- One image per question: `![](file)` on a line of its own. It is printed as wide as
  the column (a `{width=…}` after it is ignored).
- `<!-- ... -->` is a comment. A text line that would read as something else starts
  with a backslash: `\\## not a question`, `\\- [x] not an option`, `\\> not a note`.

Anything not understood is reported with its line number and the rest is read.
The scoring adjustments made after a RAT (accepted options, questions that don't
count) are not part of the file. Help page: /help/markdown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ratfile import MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS

MAX_TEXT = 5000
MAX_WARNINGS = 100                    # more are only counted
DEFAULT_OPTIONS = 4

# These run on uploaded text of any shape: no two neighbouring parts of a pattern may match
# the same characters (.*?\s*$), or a long line of spaces takes quadratic time.
QUESTION = re.compile(r"^##(?!#)\s?(.*)$")
ONLY = re.compile(r"\{\s*([it])RAT\s+only\s*\}$", re.I)            # at the end of the ## line (stripped)
RULE = re.compile(r"^---+\s*$")
OPTION = re.compile(r"^ {0,3}-\s+\[([ xX])\](?:\s(.*))?$")
NOTE = re.compile(r"^ {0,3}>\s?(.*)$")
IMAGE = re.compile(r"^\s*!\[[^\]]*\]\(\s*<?([^)<>\s]+)>?\s*\)\s*(?:\{[^}]*\}\s*)?$")
FIELD = re.compile(r"^([A-Za-z_]+)\s*:(.*)$")
FIELDS = ("name", "date", "rat_number", "team_rat")
YES, NO = {"yes", "true", "on"}, {"no", "false", "off"}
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
    has_trat: bool | None = None          # team_rat: (None: not said)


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
    out, pos = [], 0
    while (start := text.find("<!--", pos)) >= 0 and (end := text.find("-->", start + 4)) >= 0:
        out += [text[pos:start], "\n" * text.count("\n", start, end)]
        pos = end + 3
    return "".join(out) + text[pos:]


def trim(lines: list[str]) -> list[str]:
    """The lines without the empty ones before and after them."""
    full = [i for i, line in enumerate(lines) if line.strip()]
    return lines[full[0]:full[-1] + 1] if full else []


def _trim(lines: list[str]) -> str:
    return "\n".join(line.rstrip() for line in trim(lines))


def _cut(text: str, what: str, warn) -> str:
    if len(text) > MAX_TEXT:
        warn(f"{what} is longer than {MAX_TEXT} characters: cut")
        return text[:MAX_TEXT]
    return text


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value


def top_fields(text: str) -> dict[str, tuple[int, str]]:
    """The top part's fields, before the first question: {name: (line no, value)}."""
    out: dict[str, tuple[int, str]] = {}
    for no, line in enumerate(text.split("\n"), 1):
        if QUESTION.match(line):
            break
        if (m := FIELD.match(line)) and m.group(1).lower() in FIELDS:
            out.setdefault(m.group(1).lower(), (no, _unquote(m.group(2).strip()).strip()))
    return out


def wanted_number(text: str) -> int | None:
    """The `rat_number:` of a .md, if it has a good one."""
    value = top_fields(_uncomment(text)).get("rat_number", (0, ""))[1]
    return int(value) if value.isdecimal() and 0 < int(value) < 1000 else None


def from_markdown(text: str) -> Imported:
    text = _uncomment(text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    warnings: list[str] = []
    number, topic, date, has_trat = None, "", "", None
    blocks: list[tuple[int, list[tuple[int, str]]]] = []      # (line of ##, [(line no, line)])
    for no, line in enumerate(text.split("\n"), 1):
        if (m := QUESTION.match(line)):
            blocks.append((no, [(no, m.group(1).strip())]))
        elif blocks:
            blocks[-1][1].append((no, line))
        elif not line.strip() or RULE.match(line):
            continue
        elif (m := FIELD.match(line)) and m.group(1).lower() in FIELDS:
            key, value = m.group(1).lower(), _unquote(m.group(2).strip()).strip()
            if key == "name":
                topic = value
            elif key == "date" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                date = value
            elif key == "date":
                warnings.append(f"Line {no}: the date must be YYYY-MM-DD, so it is left out")
            elif key == "team_rat" and value.lower() in YES | NO:
                has_trat = value.lower() in YES
            elif key == "team_rat":
                warnings.append(f"Line {no}: team_rat must be yes or no, so it is left out")
            elif value.isdecimal() and 0 < int(value) < 1000:
                number = int(value)
            elif value:
                warnings.append(f"Line {no}: rat_number must be a whole number, so it is left out")
        else:
            warnings.append(f"Line {no}: not understood before the first question (## starts one), "
                            "so it is ignored")
    if not blocks:
        raise MarkdownError("No questions found. Each question starts with a line beginning with ##.")
    questions = [_question(i, start, lines, warnings) for i, (start, lines) in enumerate(blocks, 1)]
    kept, on = [], {"irat": 0, "trat": 0}
    for n, q in enumerate(questions, 1):
        rats = [r for r in ("irat", "trat") if q["where"] in ("both", r)]
        full = [r for r in rats if on[r] >= MAX_QUESTIONS]
        if full:
            warnings.append(f"The {full[0][0]}RAT has at most {MAX_QUESTIONS} questions, "
                            f"so question {n} and the rest are left out")
            break
        for r in rats:
            on[r] += 1
        kept.append(q)
    if not on["irat"]:
        warnings.append("Every question is marked {tRAT only}: the iRAT needs at least one, "
                        "so they are all on both")
        for q in kept:
            q["where"] = "both"
    if has_trat is None and all(q["where"] == "irat" for q in kept):
        has_trat = False                          # every question {iRAT only}: no tRAT
    if has_trat is False:
        for q in kept:
            if q["where"] == "irat":              # without a tRAT, the same as both
                q["where"] = "both"
    if len(warnings) > MAX_WARNINGS:
        warnings[MAX_WARNINGS:] = [f"And {len(warnings) - MAX_WARNINGS} more like these"]
    return Imported(number, topic, date, kept, warnings, has_trat)


def _question(n: int, start: int, lines: list[tuple[int, str]], warnings: list[str]) -> dict:
    def warn(msg: str, no: int | None = None) -> None:
        warnings.append(f"Question {n}{f' (line {no})' if no else ''}: {msg}")

    text: list[str] = []
    note: list[str] = []
    options: list[tuple[bool, list[str]]] = []
    image = None
    (_, heading), *lines = lines
    where = "both"
    if (m := ONLY.search(heading)):
        where, heading = ("irat" if m.group(1).lower() == "i" else "trat"), heading[:m.start()].rstrip()
    text.append(heading)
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
        "where": where,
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
                image_path=lambda name: name, has_trat: bool = True) -> str:
    """The editor's shape as Markdown; `image_path(name)` is how an image is referred to.
    Without a tRAT, `team_rat: no`, and no question is marked {iRAT only}."""
    out = [f"name: {topic.strip()}".rstrip()]
    if date:
        out.append(f"date: {date}")
    if number:
        out.append(f"rat_number: {number}")
    if not has_trat:
        out.append("team_rat: no")
    out.append("---")
    marks = {"irat": " {iRAT only}", "trat": " {tRAT only}"} if has_trat else {"trat": " {tRAT only}"}
    for n, q in enumerate(questions):
        first, *rest = (q.get("text") or "").strip("\n").split("\n")
        only = marks.get(q.get("where", "both"), "")
        out += [""] * (n > 0) + [f"## {first.strip()}".rstrip() + only]
        out += [_escape(line) for line in rest]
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


def template(course: str = "") -> str:
    """A starting point for writing a RAT in a text editor: the syntax in comments, two questions."""
    return f"""<!--
  {course + ": " if course else ""}a RAT to fill in and import (Import .md / .zip on the course page).
  Comments like this one are ignored. The whole syntax: Help › Drafting RATs in a text editor.

  - The top part, up to ---: name: is the RAT's name, date: is optional.
    rat_number: is optional too: leave it out and the RAT gets the next free number.
  - ## starts a question, and the rest of the line is the question. Lines below it,
    up to the options, continue it. No numbers: every sheet is shuffled anyway.
    A question is on the iRAT and the tRAT; end its ## line with {{iRAT only}} or
    {{tRAT only}} to have it on one of them. No tRAT at all: team_rat: no at the top.
  - Options: - [x] is the correct one, - [ ] the others; 2 to 5 of them.
  - > lines are a note for the staff, never printed.
  - Math: $x^2$. **bold**, *italic*, `code`. An image: ![](figures/file.png) on its own
    line, imported together with the .md (or both in a .zip).
-->
name: The RAT's name
date: YYYY-MM-DD
---
## The first question?

- [x] The correct option
- [ ] A wrong option
- [ ] A wrong option
- [ ] A wrong option

> Why the answer is right, a source, ...

## The second question, with math: if $R = 2$, then $R^2$ is

- [ ] $2$
- [x] $4$
- [ ] $8$
"""
