import json
import re

import pytest

from yarats.build_sheets import plan_sheet, render_document
from yarats.latex_text import bad_math, plain, to_latex, unbalanced_dollars
from yarats.layout import load_layout, parse_sty
from yarats.ratfile import RatFileError, load_rat, load_roster, parse_rat
from yarats.sheet_ids import display, is_valid, new_sheet_id, normalise, qr_payload

from .conftest import EXAMPLES


# ---- text and math ---------------------------------------------------------
@pytest.mark.parametrize("src,want", [
    ("If $R = \\frac{1}{2}$ and", "If $R = \\frac{1}{2}$ and"),
    ("Costs \\$5 & 10% of R_total", "Costs \\$5 \\& 10\\% of R\\_total"),
    ("Display $$J = -D\\frac{dC}{dx}$$ done", "Display \\[J = -D\\frac{dC}{dx}\\] done"),
    ("Inline \\(x^2\\) and \\[y\\]", "Inline $x^2$ and \\[y\\]"),
    ("a # b ~ c ^ d {e}", "a \\# b \\textasciitilde{} c \\textasciicircum{} d \\{e\\}"),
    ("Na⁺ → 10 µm²", "Na\\textsuperscript{+} $\\rightarrow$ 10 \\textmu{}m\\textsuperscript{2}"),
])
def test_to_latex(src, want):
    assert to_latex(src) == want


@pytest.mark.parametrize("src,bad", [
    (r"$\frac{1}{2} \cdot \ce{H2O} \celsius \text{a}$", []),
    (r"$\begin{pmatrix}1\\2\end{pmatrix}$ and $\\input$", []),     # \\ then the letters "input"
    (r"What is $\input{/etc/passwd}$?", [r"\input"]),
    (r"\(\csname input\endcsname\)", [r"\csname", r"\endcsname"]),
    (r"$x^^5cinput$", ["^^"]),                                           # ^^5c is a backslash to TeX
    (r"$$\def\x{1}$$", [r"\def", r"\x"]),
    (r"$\begin {filecontents}{a}$", [r"\begin{filecontents}"]),
    ("$\\begin%\n{pmatrix}$", [r"\begin"]),                           # not {an environment} right after
])
def test_bad_math(src, bad):
    assert bad_math(src) == bad
    if bad:                                    # printed as written, as text: no math, no command runs
        out = to_latex(src)
        assert "\\textbackslash{}" in out or "\\textasciicircum{}" in out
        assert re.fullmatch(r"(?:[^$\\]|\\[a-z]+\{\}|\\[$%{}#_&]|\n)*", out), out


def test_plain():
    assert plain("0123456789abcdef.png") == "0123456789abcdef.png"
    assert plain("PREVIEW: not a team sheet") and plain("https://yarats.example.no:8443/t/AbC_d-1")
    for bad in ["a}\\input{b", "x%y", "fig$.png", "a#b", "a~b"]:
        with pytest.raises(ValueError):
            plain(bad)


def test_unbalanced_dollars():
    assert unbalanced_dollars("cost $5")
    assert not unbalanced_dollars("$x$ and \\$5")


# ---- sheet ids -------------------------------------------------------------
def test_sheet_ids_roundtrip():
    for _ in range(2000):
        sid = new_sheet_id()
        assert is_valid(sid) and is_valid(display(sid)) and is_valid(qr_payload(sid))
        assert sid.isalnum()                                        # safe to print in LaTeX
        assert is_valid(display(sid).lower().replace("0", "o"))   # typed sloppily
        bad = ("1" if sid[0] != "1" else "2") + sid[1:]
        assert not is_valid(bad)                                    # one wrong char is caught
    assert normalise("Y1:7k3f-9qx2-m") == "7K3F9QX2M"


# ---- RAT files ---------------------------------------------------------------
def test_example_file_is_complete():
    rat = load_rat(EXAMPLES / "test_example.json", strict=True)
    assert len(rat.irat_questions) == 10
    assert rat.trat_questions == rat.irat_questions            # null = same as iRAT
    assert not rat.warnings
    assert all(len(q.options) == 4 for q in rat.irat())


def test_draft_questions_are_refused_in_strict_mode(filled_rat):
    d = json.loads(filled_rat.read_text())
    d["questions"][0]["stem"] = ""
    assert parse_rat(d).warnings
    with pytest.raises(RatFileError):
        parse_rat(d, strict=True)


def test_teams_are_numbers_and_sort_numerically():
    students = load_roster(EXAMPLES / "test_roster.json")
    assert all(s.team.isdigit() for s in students)
    order = [s.team for s in sorted(students, key=lambda s: (s.team_sort_key, s.name))]
    assert order == sorted(order, key=int)                        # 1, 2, 2, 10 -- not 1, 10, 2


def test_validation_errors(filled_rat):
    base = json.loads(filled_rat.read_text())
    parse_rat(base, strict=True)

    def broken(mutate):
        d = json.loads(filled_rat.read_text())
        mutate(d)
        with pytest.raises(RatFileError):
            parse_rat(d)

    broken(lambda d: d["questions"][0].update(correct="z"))
    broken(lambda d: d["questions"][0]["options"].append({"id": "a", "text": "dup"}))
    broken(lambda d: d["questions"][0].update(options=[{"id": "a", "text": "only"}]))
    broken(lambda d: d["questions"][0]["options"].extend({"id": c, "text": c} for c in "xy"))
    broken(lambda d: d["rat"]["irat"]["questions"].append("nope"))
    broken(lambda d: d["rat"]["irat"]["questions"].extend([f"q{i}" for i in range(5, 12)]))
    broken(lambda d: d["rat"].update(weighting={"irat": 0.5, "trat": 0.2}))
    broken(lambda d: d.update(format="other"))


# ---- planning and rendering --------------------------------------------------
def test_plan_is_reproducible_and_a_permutation(filled_rat, roster):
    rat = load_rat(filled_rat)
    st = load_roster(roster)[0]
    a = plan_sheet(rat, st, sheet_id="7K3F9QX2M", seed=42)
    b = plan_sheet(rat, st, sheet_id="7K3F9QX2M", seed=42)
    assert a == b
    assert sorted(q.question_id for q in a.questions) == sorted(rat.irat_questions)
    for q in a.questions:
        assert sorted(q.options) == sorted(o.id for o in rat.questions[q.question_id].options)


def test_render_escapes_text_keeps_math(filled_rat, roster):
    rat = load_rat(filled_rat)
    tex = render_document(rat, [plan_sheet(rat, s) for s in load_roster(roster)])
    assert "\\frac{1}{2}" in tex and "100 \\% \\& more\\_than \\#1" in tex
    assert tex.count("\\begin{iratsheet}") == 4


def test_layout_fits_frame():
    lay = load_layout()
    r = lay.bubble_radius
    for pos in range(1, int(lay.maxQ) + 1):
        for k in range(5):
            x, y = lay.bubble(pos, k)
            assert lay.mkL < x - r and x + r < lay.mkR + lay.mk        # inside the frame
            assert lay.mkT + lay.mk < y - r and y + r < lay.mkB        # between marker rows


def test_layout_versions():
    v1, cur = load_layout("v1"), load_layout()
    assert cur.version == "v2" and v1.version == "v1"
    assert v1.bubble(5, 0) == cur.bubble(5, 0)                 # rows 1-5 didn't move
    assert v1.bubble(6, 0)[1] - cur.bubble(6, 0)[1] == 3.0     # v1 had a 3 mm gap after row 5
    assert v1.bubble(16, 2)[1] - cur.bubble(16, 2)[1] == 3.0
    with pytest.raises(ValueError):
        load_layout("v9")


def test_layout_block_must_match_the_layout_fields():
    from yarats import STY_PATH
    text = STY_PATH.read_text(encoding="utf-8")
    assert parse_sty(text) == load_layout()
    with pytest.raises(RuntimeError, match="not in Layout"):
        parse_sty(text.replace("% </scan-layout>", "\\def\\irat@extra{1}\n% </scan-layout>"))
    with pytest.raises(RuntimeError, match="missing"):
        parse_sty(text.replace("\\def\\irat@bubR{2.4}", ""))
    with pytest.raises(RuntimeError, match="no '% <scan-layout>'"):
        parse_sty(text.replace("% <scan-layout>", ""))
