"""RATs too long for one A4 sheet: no text runs off a page, the later pages say whose
they are, a question that can't fit stops the build, and the RAT page counts the
students' A4 sheets right (the team sheets not among them)."""
import pytest

pytest.importorskip("fastapi")

import pypdfium2

from yarats.ratfile import Student

from .conftest import site_with_course
from .test_editor import COURSE, filled, new_rat

WORDS = "the sender waits for an acknowledgement before the window moves on "


def words(n: int) -> str:
    return (WORDS * (n // len(WORDS) + 1))[:n].strip()


@pytest.fixture
def site(tmp_path):
    app, admin = site_with_course(tmp_path, COURSE)
    app.state.yarats.store.save_students(COURSE, [
        Student("s1", "Kari Nordmann", "karino", "1"), Student("s2", "Ola Ås", "olaas", "1"),
        Student("s3", "Ingrid Bakke", "ingrba", "1")])
    return admin, app.state.yarats.builds


def draft(c, texts: list[int], option: int) -> str:
    """A RAT with a question of each length in `texts` (characters), its options `option` long."""
    rat_id = new_rat(c)
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), len(texts))
    for q, n in zip(doc["questions"], texts):
        q["text"] = words(n) + " QEND"
        for o in q["options"]:
            o["text"] = words(option) + " OEND"
    assert c.put(f"/api/rats/{rat_id}", json=doc).status_code == 200
    return rat_id


def pages(pdf) -> list[tuple[str, float]]:
    """Each page's text and the lowest point of it (in points above the page's bottom edge)."""
    out = []
    for page in pypdfium2.PdfDocument(pdf):
        text = page.get_textpage()
        boxes = [text.get_charbox(i) for i in range(text.count_chars())]
        out.append((text.get_text_range(), min((b[1] for b in boxes if b[3] > b[1]), default=842)))
    return out


def test_a_long_rat_is_printed_whole_and_every_page_says_whose_it_is(site):
    c, builds = site
    rat_id = draft(c, [700] * 6, 130)                       # question 1 doesn't fit under the answer grid
    build = builds.start(rat_id)
    assert builds.wait(build) == "done"
    got = pages(builds.pdf(build))
    assert min(low for _, low in got) >= 12 / 25.4 * 72 - 5     # nothing below the bottom margin
    text = "".join(t for t, _ in got)
    assert text.count("QEND") == 5 * 6 and text.count("OEND") == 5 * 6 * 4     # 3 students, 2 team sheets
    for whose in ("Kari Nordmann · Team 1", "Ola Ås · Team 1", "Ingrid Bakke · Team 1"):
        assert text.count(f"{whose} · page 2") == 1 and f"{whose} · page 1" not in text
    assert text.count("Team 1 · page 2") == 3 + 2
    assert not any(" · page " in t for t, _ in got if "YARATS iRAT" in t or not t.strip())


def test_the_rat_page_counts_the_students_sheets_only(site):
    c, builds = site
    build = builds.start(draft(c, [120] * 20, 45))
    assert builds.wait(build) == "done"
    assert builds.length(build).startswith("2 A4 sheets per student")           # not the team's too
    log = builds.pdf(build).with_suffix(".log")
    log.write_text(log.read_text(errors="replace").replace("YARATS-SHEET-PAGES", ""))    # an older build
    assert builds.length(build).startswith("More than one A4 sheet per student")


def test_a_question_taller_than_a_column_is_named_and_stops_the_build(site):
    c, builds = site
    rat_id = draft(c, [80, 3500, 80, 4000], 40)
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert out["ok"] and out["too_long"] == [2, 4]
    assert out["too_long_text"].startswith("Questions 2 and 4 are too long to print")
    build = builds.start(rat_id)
    assert builds.wait(build) == "failed"
    assert "Questions 2 and 4 are too long to print" in builds.store.build(build)["error"]
    assert c.post(f"/rats/{draft(c, [80, 700], 130)}/preview").json()["too_long"] == []


def test_a_question_too_tall_for_the_team_sheets_first_page_goes_to_the_next(site):
    c, builds = site
    rat_id = draft(c, [1800, 80], 40)                       # shorter than a column, not than the first page's
    assert c.post(f"/rats/{rat_id}/preview").json()["too_long"] == []
    assert min(low for _, low in pages(builds.preview_pdf(rat_id))) > 0
