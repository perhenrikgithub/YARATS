"""A RAT's question results in the site (statpages.py, web/stats.py) and the exports for
the class (yarats/report): shares of those who answered over finished sheets, the flags'
hover text, no names in anything for the class, and the results kept when a course is
archived."""
import io
import shutil
import zipfile

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.layout import LETTERS
from yarats.ratfile import Student
from yarats.web.stats import results

from .conftest import sign_in, site_with_sheets, write_filled_rat

NAMES = ["Kari Nordmann", "Ola Ås", "Per Berg", "Siv Dal", "Liv Lund", "Nils Strand"]
latex = pytest.mark.skipif(not shutil.which("pdflatex"), reason="needs pdflatex")


@pytest.fixture
def site(tmp_path):
    """The filled RAT (14 questions) with sheets for six students, a course admin signed in."""
    students = [Student(f"s{i}", name, name.split()[0].lower(), str(1 + i // 3))
                for i, name in enumerate(NAMES)]
    site = site_with_sheets(tmp_path, write_filled_rat(tmp_path), students)
    return {**site, "sheets": {s.student.id: s for s in site["planned"]}}


def answer(site, student: str, choices: dict | None = None, only: set | None = None):
    """Enter a student's sheet by hand: per question the option (as written) in `choices`,
    "blank", or else the correct one. With `only`, just those questions (unfinished)."""
    sheet, rat = site["sheets"][student], site["rat"]
    for q in sheet.questions:
        if only is not None and q.question_id not in only:
            continue
        option = (choices or {}).get(q.question_id, rat.questions[q.question_id].correct)
        letter = "blank" if option == "blank" else LETTERS[q.options.index(option)]
        site["c"].store.set_answer(sheet.sheet_id, q.position, letter, "hand")


def a_class(site):
    """Five finished sheets and one half done. m1 (correct a): 2 of 5 right, hard. m2
    (correct b): b, b, a, blank, c. Every other question right: easy."""
    answer(site, "s0", {"m1": "a", "m2": "b"})
    answer(site, "s1", {"m1": "a", "m2": "b"})
    answer(site, "s2", {"m1": "b", "m2": "a"})
    answer(site, "s3", {"m1": "b", "m2": "blank"})
    answer(site, "s4", {"m1": "c", "m2": "c"})
    answer(site, "s5", {"m1": "d"}, only={"m1"})


def test_shares_are_of_those_who_answered_over_finished_sheets(site):
    a_class(site)
    view = site["c"].rats.get(site["rat"].id)
    res = results(view)
    assert (res["finished"], res["sheets"]) == (5, 6)
    m1, m2 = res["questions"][0], res["questions"][1]
    assert m1.answered == 5 and m1.correct_share == 40 and m1.flag.key == "hard"
    assert m2.answered == 4                                             # the blank is left out
    assert [(o.letter, o.count, o.share) for o in m2.options] == [("A", 1, 25), ("B", 2, 50), ("C", 1, 25),
                                                                   ("D", 0, 0)]
    assert m2.flag is None and res["questions"][4].flag.key == "easy"


def test_the_page_shows_the_flags_with_what_they_mean(site):
    a_class(site)
    page = site["staff"].get(f"/rats/{site['rat'].id}/results").text
    assert "5 of 6 sheets finished" in page and "So far:" in page
    assert 'data-tip="&lt; 50 % answered correctly" aria-label="Hard: &lt; 50 % answered correctly"' in page
    assert 'data-tip="&gt; 90 % answered correctly" aria-label="Easy: &gt; 90 % answered correctly"' in page
    assert 'id="q14"' in page and "Plain question 14" in page
    assert all(name not in page for name in NAMES)                       # no students on the page
    assert f'href="/rats/{site["rat"].id}/results"' in site["staff"].get(f"/rats/{site['rat'].id}").text


def test_without_finished_sheets_there_is_nothing_to_export(site):
    rid = site["rat"].id
    answer(site, "s5", only={"m1"})
    assert "No finished sheets yet." in site["staff"].get(f"/rats/{rid}/results").text
    assert site["staff"].get(f"/rats/{rid}/results/export?format=csv").status_code == 409


def test_the_data_exports_have_every_option_and_no_names(site):
    a_class(site)
    rid, staff = site["rat"].id, site["staff"]
    lines = staff.get(f"/rats/{rid}/results.csv").text.splitlines()
    assert lines[0] == "rat,question,option,option_text,correct,count,share_percent,answered,flag"
    assert len(lines) == 1 + sum(len(q.options) for q in site["rat"].irat())
    assert lines[6].endswith(",2,B,$8$,1,2,50,4,")                      # m2's B, the correct one
    data = staff.get(f"/rats/{rid}/results/export?format=json&questions=hard").json()
    assert [q["number"] for q in data["questions"]] == [1]
    assert data["questions"][0]["flag"] == {"key": "hard", "meaning": "< 50 % answered correctly"}
    text = staff.get(f"/rats/{rid}/results/export?format=csv&questions=chosen&q=m2&q=m4").text
    assert all(name not in text for name in NAMES)
    assert {line.split(",")[1] for line in text.splitlines()[1:]} == {"2", "4"}


def test_every_students_answers_are_for_the_staff(site):
    a_class(site)
    rows = site["staff"].get(f"/rats/{site['rat'].id}/answers.csv").text.splitlines()
    assert rows[0].startswith("student_id,name,login,team,Q1,Q1 correct,Q2,Q2 correct")
    assert len(rows) == 6                                               # the five finished sheets
    siv = next(r for r in rows if r.startswith("s3,"))
    assert siv.startswith("s3,Siv Dal,siv,2,B,0,,,")                     # m1 wrong, m2 blank
    outsider = TestClient(site["app"])
    sign_in(outsider, "other@example.com")
    assert outsider.get(f"/rats/{site['rat'].id}/answers.csv").status_code == 404
    assert outsider.get(f"/rats/{site['rat'].id}/results").status_code == 404
    assert outsider.get(f"/rats/{site['rat'].id}/results/export?format=json").status_code == 404


def test_the_exports_options_are_checked(site):
    a_class(site)
    rid, staff = site["rat"].id, site["staff"]
    assert staff.get(f"/rats/{rid}/results/export?format=doc").status_code == 422
    assert staff.get(f"/rats/{rid}/results/export?format=csv&numbers=lots").status_code == 422
    r = staff.get(f"/rats/{rid}/results/export?format=csv&questions=chosen")
    assert r.status_code == 422 and "No questions fit" in r.text


def test_the_powerpoint_has_editable_charts_and_a_reveal_slide(site):
    pptx = pytest.importorskip("pptx")
    a_class(site)
    r = site["staff"].get(f"/rats/{site['rat'].id}/results/export?format=pptx&questions=chosen&q=m4&q=q5")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    deck = pptx.Presentation(io.BytesIO(r.content))
    slides = list(deck.slides)
    assert len(slides) == 1 + 2 * 2                                     # title, then per question two
    charts = [[s.chart for s in slide.shapes if s.has_chart] for slide in slides[1:]]
    assert [len(c) for c in charts] == [0, 1, 0, 1]  # no chart before the answer
    revealed = charts[1][0]                                             # m4: B is correct, and all chose it
    assert list(revealed.plots[0].categories) == ["A", "B ✓", "C", "D", "E"]
    assert list(revealed.plots[0].series[0].values) == [0, 100, 0, 0, 0]
    hidden = site["staff"].get(f"/rats/{site['rat'].id}/results/export?format=pptx&questions=chosen&q=m4"
                               "&answer=hidden")
    chart, = [s.chart for slide in list(pptx.Presentation(io.BytesIO(hidden.content)).slides)[1:]
              for s in slide.shapes if s.has_chart]
    assert list(chart.plots[0].categories) == ["A", "B", "C", "D", "E"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        text = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    assert "Costs 100 % &amp; more_than #1?" in text
    assert "Easy" not in text                                           # flags are for the staff only
    assert all(name not in text for name in NAMES)


@latex
def test_the_slides_handout_figures_and_latex_source_are_made(site):
    a_class(site)
    rid, staff = site["rat"].id, site["staff"]
    pdf = staff.get(f"/rats/{rid}/results/export?questions=chosen&q=m1&q=m2")    # PDF slides: the default
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert 'filename="test-rat_results.pdf"' in pdf.headers["content-disposition"]
    hand = staff.get(f"/rats/{rid}/results/export?format=handout&questions=hard&aspect=4:3")
    assert hand.status_code == 200 and hand.content.startswith(b"%PDF")
    figs = staff.get(f"/rats/{rid}/results/export?format=png&questions=chosen&q=m1&q=m2&answer=marked")
    with zipfile.ZipFile(io.BytesIO(figs.content)) as z:
        assert sorted(z.namelist()) == ["results/figures.pdf", "results/q01-answer.png",
                                        "results/q02-answer.png"]
        assert z.read("results/q01-answer.png").startswith(b"\x89PNG")
    figs = staff.get(f"/rats/{rid}/results/export?format=png&questions=chosen&q=m1")   # revealed
    with zipfile.ZipFile(io.BytesIO(figs.content)) as z:
        assert sorted(z.namelist()) == ["results/figures.pdf", "results/q01-answer.png",
                                        "results/q01-question.png"]
    src = staff.get(f"/rats/{rid}/results/export?format=latex")
    with zipfile.ZipFile(io.BytesIO(src.content)) as z:
        names = set(z.namelist())
        assert {"results/results.tex", "results/handout.tex", "results/yarats-results.sty",
                "results/figures/q14-chart.tex", "results/figures/q14-answer.tex",
                "results/results.csv"} <= names
        deck = z.read("results/results.tex").decode()
        table = z.read("results/results.csv").decode()
    assert r"\visible<2| handout:1>{\input{figures/q01-answer}}" in deck
    assert "figures/q01-chart}" not in deck                              # no chart before the answer
    assert r"Costs 100 \% \& more\_than \#1?" in deck                    # text through to_latex
    assert "Hard" not in deck and "Easy" not in deck                    # flags are for the staff only
    assert all(name not in deck for name in NAMES)
    assert "option_text" in table and "three" in table


def test_the_latex_sources_csv_holds_no_formulas(site, tmp_path):
    """An option written as a formula is text in the spreadsheet of whoever opens the zip."""
    from yarats.report import latex
    monkeyed = [["question", "option"], [1, '=HYPERLINK("http://x","y")'], [2, "-3"]]
    original, latex.rows = latex.rows, lambda report: monkeyed
    try:
        a_class(site)
        src = site["staff"].get(f"/rats/{site['rat'].id}/results/export?format=latex")
    finally:
        latex.rows = original
    with zipfile.ZipFile(io.BytesIO(src.content)) as z:
        lines = z.read("results/results.csv").decode().splitlines()
    assert lines == ["question,option", '1,"\'=HYPERLINK(""http://x"",""y"")"', "2,-3"]


def test_archiving_the_course_keeps_the_results_without_names(site):
    a_class(site)
    c, rid, staff = site["c"], site["rat"].id, site["staff"]
    c.store.update_course(site["course"], end_action="archive", end_at="2000-01-01T00:00:00+00:00")
    assert c.courses.run_due() == [(site["course"], "archive")]
    view = c.rats.get(rid)
    assert view.state == "archived" and not view.key.sheets            # the sheets went
    kept = view.row["results"]
    assert all(name not in kept for name in NAMES) and '"s0"' not in kept
    res = results(view)
    assert res["archived"] and (res["finished"], res["sheets"]) == (5, 6)
    assert res["questions"][1].options[1].share == 50 and res["questions"][0].flag.key == "hard"
    page = staff.get(f"/rats/{rid}/results").text
    assert "5 sheets, kept when the course was archived" in page and "answers.csv" not in page
    assert f'href="/rats/{rid}/results"' in staff.get(f"/rats/{rid}").text
    assert staff.get(f"/rats/{rid}/answers.csv").status_code == 404
    exported = staff.get(f"/rats/{rid}/results/export?format=json").json()
    assert exported["questions"][1]["options"][1]["count"] == 2
