"""Writing a RAT in the site: a new draft, saving from the editor (revisions,
problems, what can't be saved), building its sheets, deleting a draft; and the
text formatting the sheets print (**bold**, *italic*, `code`)."""
import json
import re
import shutil

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.latex_text import to_latex
from yarats.ratfile import Student
from yarats.web.app import create_app
from yarats.web.builds import length_text

from .conftest import sign_in

COURSE = "ttm4100-2027v"


@pytest.fixture
def site(tmp_path):
    app = create_app(tmp_path / "data")
    app.state.yarats.store.add_course(COURSE, "TTM4100", "2027V", "Kommunikasjon")
    admin = TestClient(app)
    sign_in(admin, "boss@example.com", course=COURSE, role="admin")
    return {"app": app, "admin": admin, "store": app.state.yarats.store}


def new_rat(c) -> str:
    r = c.post(f"/courses/{COURSE}/rats/new", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/edit")
    return r.headers["location"].split("/")[2]


def filled(doc, n=2):
    """The editor's document with n complete questions."""
    qs = [{"id": f"q{i:02d}", "text": f"Question **{i}**: $x^{i}$ is", "note": "from the book",
           "correct": "b", "options": [{"id": o, "text": f"${o}$"} for o in "abcd"]} for i in range(1, n + 1)]
    return {"revision": doc["revision"], "number": doc["number"], "topic": "Transport layer",
            "date": "2027-02-10", "questions": qs}


def test_the_course_page_lists_rats_by_number(site):
    c = site["admin"]
    ids = [new_rat(c) for _ in range(3)]                  # RAT 1, 2 and 3
    for day, rat_id in enumerate(ids, 1):                 # RAT 3 the newest (the store's order)
        site["store"].update_rat(rat_id, created=f"2026-01-0{day}T12:00:00")
    page = c.get(f"/courses/{COURSE}").text
    at = [page.index(f'href="/rats/{i}') for i in ids]
    assert at == sorted(at)


def test_a_new_draft_opens_in_the_editor(site):
    c, store = site["admin"], site["store"]
    rat_id = new_rat(c)
    assert rat_id == f"{COURSE}-rat01" and new_rat(c) == f"{COURSE}-rat02"       # the next number
    page = c.get(f"/rats/{rat_id}/edit").text
    assert "initEditor(" in page and "katex.min.js" in page
    doc = c.get(f"/api/rats/{rat_id}").json()
    assert (doc["number"], doc["title"], doc["editable"], len(doc["questions"])) == (1, "RAT 1", True, 1)
    assert len(doc["questions"][0]["options"]) == 4
    assert {p["field"] for p in doc["problems"]} == {"text", "options", "correct"}
    assert "Draft" in c.get(f"/courses/{COURSE}").text and store.rat(rat_id)["state"] == "draft"


def test_saving_and_problems(site):
    c = site["admin"]
    rat_id = new_rat(c)
    doc = c.get(f"/api/rats/{rat_id}").json()
    saved = c.put(f"/api/rats/{rat_id}", json=filled(doc)).json()
    assert saved["revision"] == doc["revision"] + 1 and saved["problems"] == []
    assert saved["title"] == "RAT 1 · Transport layer"
    view = site["app"].state.yarats.rats.get(rat_id)                  # what the sheets are built from
    assert view.rat.title == "RAT 1 · Transport layer" and view.rat.date == "2027-02-10"
    assert view.rat.irat_questions == ["q01", "q02"] and view.rat.questions["q01"].note == "from the book"
    assert view.rat.questions["q02"].correct == "b" and view.rat.course["code"] == "TTM4100"

    stale = c.put(f"/api/rats/{rat_id}", json=filled(doc)).json()   # opened before that save
    assert stale["error"] == "conflict" and "Boss" in stale["hint"]

    worse = filled(saved)
    worse["questions"][0].update(text="", correct="z")
    worse["questions"][1]["text"] = "Unclosed $x"
    worse["number"] = None
    probs = c.put(f"/api/rats/{rat_id}", json=worse).json()["problems"]
    assert [(p["q"], p["field"]) for p in probs] == [(1, "text"), (1, "correct"), (2, "text")]

    now = c.get(f"/api/rats/{rat_id}").json()
    one_option = dict(worse["questions"][0], options=[{"id": "a", "text": "x"}])
    for bad in ({"questions": []}, {"questions": [one_option]}, {"questions": [worse["questions"][0]] * 2},
                {"date": "10.02.2027"}):
        assert c.put(f"/api/rats/{rat_id}", json={**filled(now), **bad}).status_code == 422, bad

    c.put(f"/api/rats/{rat_id}", json={**filled(now), "number": 1})
    other = new_rat(c)                                                # number 2; make it 1 as well
    d2 = c.get(f"/api/rats/{other}").json()
    assert any("has number 1" in p["text"] for p in
               c.put(f"/api/rats/{other}", json={**filled(d2), "number": 1}).json()["problems"])


def test_rights_and_locks(site):
    c, store, app = site["admin"], site["store"], site["app"]
    rat_id = new_rat(c)
    doc = c.get(f"/api/rats/{rat_id}").json()
    ta = TestClient(app)
    sign_in(ta, "ta@example.com", course=COURSE)
    assert ta.get(f"/rats/{rat_id}/edit").status_code == 200
    assert ta.get(f"/api/rats/{rat_id}").json()["editable"] is False
    assert ta.put(f"/api/rats/{rat_id}", json=filled(doc)).status_code == 403
    assert ta.post(f"/courses/{COURSE}/rats/new").status_code == 403
    assert c.post(f"/rats/{rat_id}/build").status_code == 409            # problems first
    assert c.get(f"/courses/{COURSE}/rats/new").status_code == 405       # the RAT-file page is gone

    gone = new_rat(c)
    assert c.post(f"/rats/{gone}/delete", follow_redirects=False).status_code == 303
    assert store.rat(gone) is None                                       # a draft goes at once
    assert store.audit("rat", gone)[0]["new"] == "deleted (a draft)"


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_written_in_the_editor_then_built(site):
    c, store, app = site["admin"], site["store"], site["app"]
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1"),
                                 Student("s2", "Ola Ås", "ola", "2")])
    rat_id = new_rat(c)
    doc = c.get(f"/api/rats/{rat_id}").json()
    c.put(f"/api/rats/{rat_id}", json=filled(doc, 3))
    assert "build sheets for 2 students" in c.get(f"/rats/{rat_id}").text
    assert c.post(f"/rats/{rat_id}/build", follow_redirects=False).status_code == 303
    build = store.builds(rat_id)[0]["id"]
    assert app.state.yarats.builds.wait(build) == "done"
    tex = (app.state.yarats.builds.folder / str(build) / "sheets.tex").read_text()
    assert r"Question \textbf{1}: $x^1$ is" in tex and "from the book" not in tex     # notes aren't printed
    assert store.rat(rat_id)["state"] == "printed"
    assert "one A4 sheet per student" in c.get(f"/rats/{rat_id}").text
    built = c.get(f"/api/rats/{rat_id}").json()
    assert built["mode"] == "fix" and built["answered"] is False
    more = filled(built, 4)                                           # a question more: not on the sheets
    assert c.put(f"/api/rats/{rat_id}", json=more).status_code == 409
    assert c.post(f"/rats/{rat_id}/delete", follow_redirects=False).status_code == 303   # nothing scanned yet
    assert store.rat(rat_id)["delete_at"]                             # deleted a day from now


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_a_printed_rat_is_deleted_a_day_after_asking_unless_kept(site):
    c, store, app = site["admin"], site["store"], site["app"]
    courses = app.state.yarats.courses
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1"),
                                 Student("s2", "Ola Ås", "ola", "2")])
    rat_id = new_rat(c)
    c.put(f"/api/rats/{rat_id}", json=filled(c.get(f"/api/rats/{rat_id}").json(), 2))
    c.post(f"/rats/{rat_id}/build")
    build = store.builds(rat_id)[0]["id"]
    assert app.state.yarats.builds.wait(build) == "done"
    folder = app.state.yarats.builds.folder / str(build)
    page = c.get(f"/rats/{rat_id}").text
    assert 'data-dialog="delete-rat"' in page and "Delete in 24" in page and "Type <b>" not in page

    r = c.post(f"/rats/{rat_id}/delete", follow_redirects=False)        # not downloaded: no word to type
    assert r.status_code == 303 and r.headers["location"] == f"/rats/{rat_id}"
    assert store.rat(rat_id)["delete_at"] and folder.is_dir()            # nothing gone yet
    page = c.get(f"/rats/{rat_id}").text
    assert "will be deleted" in page and "Keep the RAT" in page and 'data-dialog="delete-rat"' not in page
    assert "Deleted " in c.get(f"/courses/{COURSE}").text                # the course page's badge
    assert "Download what you need before" in page and f"/builds/{build}/sheets.pdf" in page
    for url in (f"/builds/{build}/sheets.pdf", f"/rats/{rat_id}/export.csv", f"/rats/{rat_id}/results.csv",
                f"/rats/{rat_id}/answers.csv", f"/rats/{rat_id}/markdown", f"/courses/{COURSE}/rats.zip",
                f"/courses/{COURSE}/scores.csv", f"/rats/{rat_id}/results", f"/rats/{rat_id}/edit"):
        assert c.get(url).status_code == 200, url                        # everything can still be downloaded
    assert c.post(f"/rats/{rat_id}/build").status_code == 409
    assert c.post(f"/rats/{rat_id}/unlock").status_code == 409
    assert c.post(f"/rats/{rat_id}/delete").status_code == 409
    ta = TestClient(app)
    sign_in(ta, "ta@example.com", course=COURSE)
    assert ta.post(f"/rats/{rat_id}/keep").status_code == 403            # admins only
    assert "Keep the RAT" not in ta.get(f"/rats/{rat_id}").text
    c.post(f"/rats/{rat_id}/keep")
    assert store.rat(rat_id)["delete_at"] is None
    assert [(a["field"], a["new"] is None) for a in store.audit("rat", rat_id)][:2] == [
        ("delete_at", True), ("delete_at", False)]                       # asked, then kept: logged

    # downloaded: the sheets may be printed, so the admin types "RAT 1" to throw them away
    assert c.get(f"/builds/{build}/sheets.pdf").status_code == 200
    page = c.get(f"/rats/{rat_id}").text
    assert "Type <b>RAT 1</b>" in page and "The sheets were downloaded" in page
    for typed in ("", "RAT 2"):
        r = c.post(f"/rats/{rat_id}/unlock", data={"confirm": typed})
        assert r.status_code == 422 and "Type RAT 1" in r.text
        assert c.post(f"/rats/{rat_id}/delete", data={"confirm": typed}).status_code == 422
    assert store.rat(rat_id)["state"] == "printed" and not store.rat(rat_id)["delete_at"]
    r = c.post(f"/rats/{rat_id}/delete", data={"confirm": " rat  1 "}, follow_redirects=False)
    assert r.status_code == 303

    # a day later the timer deletes it, unless a sheet was scanned or marked meanwhile
    sheet = app.state.yarats.rats.get(rat_id).key.sheets[0].sheet_id
    store.set_no_sheet(sheet, "absent", 0)
    store.set_rat_delete(rat_id, "2000-01-01T00:00:00+00:00")
    assert courses.run_due_rats() == [] and store.rat(rat_id)["delete_at"] is None
    assert store.audit("rat", rat_id)[0]["new"].startswith("kept: its sheets were scanned")
    store.clear_no_sheet(sheet)
    store.set_rat_delete(rat_id, "2000-01-01T00:00:00+00:00")
    assert courses.run_due_rats() == [rat_id]
    assert store.rat(rat_id) is None and store.builds(rat_id) == [] and not folder.exists()
    assert store.audit("rat", rat_id)[0]["new"] == ("deleted a day after asking: its 2 built sheets "
                                                    "thrown away")


@pytest.mark.parametrize("text, latex", [
    ("**bold** and *it* and `a_b`", r"\textbf{bold} and \emph{it} and \texttt{a\_b}"),
    ("***both***", r"\textbf{\emph{both}}"),
    (r"cost \$5, \*star\* and 2 * 3", r"cost \$5, *star* and 2 * 3"),
    ("$a*b*c$ then *x*", r"$a*b*c$ then \emph{x}"),
    ("**$x$ is**", "**$x$ is**"),                                     # not across math
    ("50% & #1", r"50\% \& \#1"),
])
def test_text_formatting_on_the_sheet(text, latex):
    assert to_latex(text) == latex


def test_old_rats_get_a_number(site):
    app = site["app"]
    options = [{"id": "a", "text": "1"}, {"id": "b", "text": "2"}]
    data = {"format": "yarats/rat-v1",
            "rat": {"id": "r3", "title": "RAT 3 · Old", "irat": {"questions": ["q1"]}},
            "questions": [{"id": "q1", "stem": "x", "options": options, "correct": "a"}]}
    from yarats.ratfile import parse_rat
    app.state.yarats.rats.import_rat(parse_rat(data), json.loads(json.dumps(data)), COURSE)
    assert site["store"].rat("r3")["number"] == 3
    assert new_rat(site["admin"]) == f"{COURSE}-rat04"
    assert re.search(r"RAT 3 · Old", site["admin"].get("/rats/r3/edit").text)


def test_copy_a_rat_from_another_semester(site):
    c, store, app = site["admin"], site["store"], site["app"]
    source = new_rat(c)
    doc = c.get(f"/api/rats/{source}").json()
    c.put(f"/api/rats/{source}", json=filled(doc, 3))
    boss = store.user_by_email("boss@example.com")["id"]
    store.add_course("ttm4100-2028v", "TTM4100", "2028V", "Kommunikasjon")
    store.add_course("ttm4200-2027v", "TTM4200", "2027V", "Nett")
    store.set_role("ttm4100-2028v", boss, "admin")
    store.set_role("ttm4200-2027v", boss, "ta")                    # a TA there: its RATs aren't offered
    other = TestClient(app)
    sign_in(other, "boss2@example.com", course="ttm4200-2027v", role="admin")
    theirs = other.post("/courses/ttm4200-2027v/rats/new", follow_redirects=False).headers["location"]
    store.archive_course(COURSE)                                    # archived RATs can be copied too

    page = c.get("/courses/ttm4100-2028v/rats/copy").text
    assert "RAT 1 · Transport layer" in page and "TTM4100 2027V" in page and "TTM4200" not in page
    r = c.post("/courses/ttm4100-2028v/rats/copy", data={"source": source}, follow_redirects=False)
    assert r.status_code == 303
    copy = r.headers["location"].split("/")[2]
    assert copy == "ttm4100-2028v-rat01"
    got = c.get(f"/api/rats/{copy}").json()
    assert (got["title"], got["date"], got["state"]) == ("RAT 1 · Transport layer", "", "draft")
    assert [q["text"] for q in got["questions"]] == [q["text"] for q in filled(doc, 3)["questions"]]
    assert got["questions"][0]["note"] == "from the book" and got["questions"][0]["correct"] == "b"
    assert got["editable"] and got["problems"] == []
    assert store.rat(source)["state"] == "archived"                 # the source is untouched
    theirs = theirs.split("/")[2]
    assert c.post("/courses/ttm4100-2028v/rats/copy", data={"source": theirs}).status_code == 404


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_preview_sheet(site):
    c = site["admin"]
    rat_id = new_rat(c)
    doc = c.get(f"/api/rats/{rat_id}").json()
    c.put(f"/api/rats/{rat_id}", json=filled(doc, 3))
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert out["ok"] and out["pages"] <= 2 and "one A4 sheet" in out["length"]
    pdf = c.get(out["url"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    broken = filled(c.get(f"/api/rats/{rat_id}").json(), 3)
    broken["questions"][1]["text"] = r"What is $\blueA{x}$?"           # KaTeX has it, LaTeX doesn't
    c.put(f"/api/rats/{rat_id}", json=broken)
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert not out["ok"] and out["question"] == 2 and "Undefined control sequence" in out["error"]

    long = filled(c.get(f"/api/rats/{rat_id}").json(), 20)
    for q in long["questions"]:
        q["text"] = "A long question about the transport layer and its many details. " * 6
        q["options"] = [{"id": o, "text": "An option that says quite a lot about it " * 2} for o in "abcde"]
    c.put(f"/api/rats/{rat_id}", json=long)
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert out["ok"] and out["pages"] > 2 and "A4 sheets per student" in out["length"]

    site["store"].save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1"),
                                         Student("s2", "Ola Ås", "ola", "2")])
    c.post(f"/rats/{rat_id}/build")
    assert site["app"].state.yarats.builds.wait(site["store"].builds(rat_id)[0]["id"]) == "done"
    assert re.search(r"[2-9] A4 sheets per student", c.get(f"/rats/{rat_id}").text)


def test_sheet_length_text():
    assert length_text(1) == "1 page: one A4 sheet, the back is empty"
    assert length_text(2) == "2 pages: one A4 sheet, both sides"
    assert length_text(3) == "3 pages, printed as 4: 2 A4 sheets per student"
    assert length_text(4) == "4 pages: 2 A4 sheets per student"



# ---- after the sheets are built: fixing text, unlocking, scoring, images ----------------
@pytest.fixture
def built(site):
    """A RAT of 3 questions (option b correct) built for three students. Kari answers b
    everywhere (3/3), Ola c to question 1 and b to the rest (2/3); Per has no sheet and a
    score of 2 entered by hand."""
    if not shutil.which("pdflatex"):
        pytest.skip("pdflatex not installed")
    c, store, app = site["admin"], site["store"], site["app"]
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1"),
                                 Student("s2", "Ola Ås", "ola", "1"), Student("s3", "Per Berg", "per", "2")])
    rat_id = new_rat(c)
    c.put(f"/api/rats/{rat_id}", json=filled(c.get(f"/api/rats/{rat_id}").json(), 3))
    c.post(f"/rats/{rat_id}/build")
    assert app.state.yarats.builds.wait(store.builds(rat_id)[0]["id"]) == "done"
    view = app.state.yarats.rats.get(rat_id)
    by_student = {s.student.id: s for s in view.key.sheets}

    def answer(student, choices):
        sheet = by_student[student]
        for q in sheet.questions:
            letter = "ABCDE"[q.options.index(choices[q.question_id])]
            store.set_answer(sheet.sheet_id, q.position, letter, "manual")
    answer("s1", {"q01": "b", "q02": "b", "q03": "b"})
    answer("s2", {"q01": "c", "q02": "b", "q03": "b"})
    store.set_no_sheet(by_student["s3"].sheet_id, "score", 2)
    return {**site, "rat": rat_id, "sheets": by_student}


def points(site, rat_id):
    view = site["app"].state.yarats.rats.get(rat_id)
    return {st["student"]["id"]: (st["points"], st["max_points"]) for st in view.sheets.states()}


def test_fixing_text_after_the_sheets_are_built(built):
    c, rat_id = built["admin"], built["rat"]
    doc = c.get(f"/api/rats/{rat_id}").json()
    assert doc["mode"] == "fix" and doc["answered"] is True
    fix = filled(doc, 3)
    for text in ("Question **1**: $x^1$ is", "Question 1: $x^1$ is…", "Question 1: $x^1$ is"):   # typing
        fix["questions"][0]["text"] = text
        fix["revision"] = c.put(f"/api/rats/{rat_id}", json=fix).json()["revision"]
    log = c.get(f"/api/rats/{rat_id}").json()["changes"]
    assert [(e["summary"], e["old"], e["new"]) for e in log] == [
        ("Question 1: the text", "Question **1**: $x^1$ is", "Question 1: $x^1$ is")]   # one entry
    assert built["app"].state.yarats.rats.get(rat_id).rat.questions["q01"].stem == "Question 1: $x^1$ is"
    for bad in ({"text": ""}, {"correct": "c"}, {"options": fix["questions"][0]["options"][:3]}):
        broken = filled(c.get(f"/api/rats/{rat_id}").json(), 3)
        broken["questions"][0].update(bad)
        assert c.put(f"/api/rats/{rat_id}", json=broken).status_code == 409, bad
    assert c.post(f"/rats/{rat_id}/unlock").status_code == 409                     # answers are in


def test_edit_the_questions_before_scanning(site):
    if not shutil.which("pdflatex"):
        pytest.skip("pdflatex not installed")
    c, store, app = site["admin"], site["store"], site["app"]
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1")])
    rat_id = new_rat(c)
    c.put(f"/api/rats/{rat_id}", json=filled(c.get(f"/api/rats/{rat_id}").json(), 2))
    c.post(f"/rats/{rat_id}/build")
    app.state.yarats.builds.wait(store.builds(rat_id)[0]["id"])
    assert c.post(f"/rats/{rat_id}/unlock", follow_redirects=False).status_code == 303
    doc = c.get(f"/api/rats/{rat_id}").json()
    assert doc["mode"] == "draft" and store.builds(rat_id) == []
    assert app.state.yarats.rats.get(rat_id).key.sheets == []
    assert doc["changes"][0]["kind"] == "unlock"
    assert c.put(f"/api/rats/{rat_id}", json=filled(doc, 3)).status_code == 200     # a question more


def test_scoring_another_option_or_not_counted(built):
    c, rat_id = built["admin"], built["rat"]
    assert points(built, rat_id) == {"s1": (3, 3), "s2": (2, 3), "s3": (2, 3)}
    assert c.get(f"/courses/{COURSE}/scores.csv").text.strip().splitlines()[0] == (
        "student_id,name,login,team,Total (%)")                                    # the tRAT not held: no RAT
    c.post(f"/rats/{rat_id}/trat/cancel")                                          # the iRAT counts 100 %
    course_csv = c.get(f"/courses/{COURSE}/scores.csv").text                      # sent to Canvas
    header, *rows = course_csv.strip().splitlines()
    assert header == "student_id,name,login,team,Total (%),iRAT 1 (of 3),RAT 1 total (%)"
    assert len(rows) == 3 and "s1,Kari Nordmann,kari,1,100.0,3,100.0" in rows
    url = f"/api/rats/{rat_id}/scoring"
    assert c.post(url, json={"question": "q01", "accepted": ["b", "c"]}).status_code == 422   # no reason
    same = {"question": "q01", "accepted": ["b"], "reason": "x"}                   # the scoring it has
    assert c.post(url, json=same).status_code == 422
    assert c.post(url, json={"question": "q01", "accepted": [], "reason": "x"}).status_code == 422

    dry = c.post(url, json={"question": "q01", "accepted": ["b", "c"], "dry_run": True}).json()["impact"]
    assert (dry["changed"], dry["students"], dry["before"], dry["after"]) == (1, 2, 83.3, 100.0)
    assert points(built, rat_id)["s2"] == (2, 3)                                   # a dry run changes nothing
    why = "c can be argued for"
    done = c.post(url, json={"question": "q01", "accepted": ["b", "c"], "reason": why}).json()
    assert done["ok"] and points(built, rat_id) == {"s1": (3, 3), "s2": (3, 3), "s3": (2, 3)}
    entry = done["doc"]["changes"][0]
    assert (entry["summary"], entry["old"], entry["new"], entry["reason"]) == (
        "Question 1: scoring", "“$b$” gives the point", "“$b$” and “$c$” give the point", why)
    page = c.get(f"/rats/{rat_id}").text
    assert "Scoring adjusted" in page and "after they were downloaded for Canvas" in page
    assert "changed after the scores were downloaded" in c.get(f"/courses/{COURSE}").text
    assert "changed after the scores were downloaded" in c.get(f"/courses/{COURSE}/scores").text

    dropped = c.post(url, json={"question": "q01", "accepted": ["b"], "counts": False,
                                "reason": "unclear for everyone"}).json()
    assert dropped["impact"]["max_after"] == 2 and dropped["impact"]["hand_scores"] == 1
    assert points(built, rat_id) == {"s1": (2, 2), "s2": (2, 2), "s3": (2, 2)}     # Per's hand score stays 2
    assert "entered by hand" in c.get(f"/rats/{rat_id}").text
    assert "doesn't count" in c.get(f"/api/rats/{rat_id}").json()["changes"][0]["new"]

    back = c.post(url, json={"question": "q01", "accepted": ["b"], "reason": "decided against it"}).json()
    assert back["ok"] and points(built, rat_id)["s2"] == (2, 3)
    q = built["app"].state.yarats.rats.get(rat_id).rat.questions["q01"]
    assert q.accepted == [] and q.counts and q.points_for == {"b"}
    csv = c.get(f"/courses/{COURSE}/scores.csv").text
    assert "Ola Ås" in csv
    ta = TestClient(built["app"])
    sign_in(ta, "ta@example.com", course=COURSE)
    assert ta.post(url, json={"question": "q01", "accepted": ["c"], "reason": "x"}).status_code == 403


def test_images(site):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    c, store, app = site["admin"], site["store"], site["app"]
    rat_id = new_rat(c)
    png = cv2.imencode(".png", np.full((40, 80), 128, np.uint8))[1].tobytes()
    assert c.post(f"/api/rats/{rat_id}/images", files={"image": ("x.gif", b"GIF89a....")}).status_code == 422
    up = c.post(f"/api/rats/{rat_id}/images", files={"image": ("figure.png", png)}).json()
    assert re.fullmatch(r"[0-9a-f]{16}\.png", up["name"]) and c.get(up["url"]).content == png
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), 2)
    doc["questions"][1].update(image=up["name"])
    c.put(f"/api/rats/{rat_id}", json=doc)
    got = c.get(f"/api/rats/{rat_id}").json()["questions"][1]
    assert (got["image"], got["image_url"]) == (up["name"], up["url"])
    assert c.put(f"/api/rats/{rat_id}", json={**doc, "questions": [
        dict(doc["questions"][0], image="../../secret.png")]}).status_code == 422

    copy = c.post(f"/courses/{COURSE}/rats/copy", data={"source": rat_id}, follow_redirects=False)
    copied = copy.headers["location"].split("/")[2]
    assert c.get(c.get(f"/api/rats/{copied}").json()["questions"][1]["image_url"]).content == png
    if shutil.which("pdflatex"):
        out = c.post(f"/rats/{rat_id}/preview").json()
        assert out["ok"], out
        store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1")])
        c.post(f"/rats/{rat_id}/build")
        build = store.builds(rat_id)[0]["id"]
        assert app.state.yarats.builds.wait(build) == "done"
        tex = (app.state.yarats.builds.folder / str(build) / "sheets.tex").read_text()
        assert rf"\begin{{iratquestion}}[\iratimage{{{up['name']}}}]" in tex
    assert c.post(f"/rats/{copied}/delete", follow_redirects=False).status_code == 303
    assert not (app.state.yarats.data / "images" / copied).exists()


def test_a_copy_warns_about_scoring_changed_where_it_came_from(built):
    """A question that didn't count, or whose key was wrong, carries that into every copy:
    the copy page says so, the editor warns until someone has checked it, and a key
    corrected after the RAT is the copy's key."""
    c, store, rat_id = built["admin"], built["store"], built["rat"]
    url = f"/api/rats/{rat_id}/scoring"
    why = "unclear for everyone"
    c.post(url, json={"question": "q01", "accepted": ["b"], "counts": False, "reason": why})
    c.post(url, json={"question": "q02", "accepted": ["c"], "reason": "the key was wrong"})
    store.add_course("ttm4100-2028v", "TTM4100", "2028V", "Kommunikasjon")
    store.set_role("ttm4100-2028v", store.user_by_email("boss@example.com")["id"], "admin")

    page = c.get("/courses/ttm4100-2028v/rats/copy").text
    assert "Copy a RAT from another course or semester" in page
    assert "2 questions with a scoring change" in page and "unclear for everyone" in page
    copy = c.post("/courses/ttm4100-2028v/rats/copy", data={"source": rat_id},
                  follow_redirects=False).headers["location"].split("/")[2]
    got = c.get(f"/api/rats/{copy}").json()
    assert got["copied_from"]["where"] == "TTM4100 2027V · RAT 1 · Transport layer"
    q1, q2, q3 = got["questions"]
    assert q1["history"] == [{"where": "TTM4100 2027V · RAT 1 · Transport layer", "what": "doesn't count",
                              "reason": "unclear for everyone"}] and q1["correct"] == "b"
    assert q2["correct"] == "c" and "the key was wrong" in q2["history"][0]["reason"]
    assert "this copy has that option as the correct one" in q2["history"][0]["what"]
    assert q3["history"] == [] and (q1["counts"], q1["accepted"]) == (True, [])     # a fresh start
    assert "Copied from" in c.get(f"/rats/{copy}/edit").text

    q1["history"] = []                                                  # "Checked, hide this"
    c.put(f"/api/rats/{copy}", json={**got, "questions": [q1, q2, q3]})
    again = c.get(f"/api/rats/{copy}").json()
    assert again["questions"][0]["history"] == [] and again["questions"][1]["history"]


# ---- a tRAT that differs from the iRAT ------------------------------------------------
WHERE = ["both", "irat", "trat", "both"]


def test_questions_on_the_irat_or_the_trat_only(site):
    c, app = site["admin"], site["app"]
    rat_id = new_rat(c)
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), 4)
    for q, where in zip(doc["questions"], WHERE):
        q["where"] = where
    saved = c.put(f"/api/rats/{rat_id}", json=doc).json()
    assert saved["problems"] == [] and saved["has_trat"] is True
    assert [q["where"] for q in saved["questions"]] == WHERE                    # in the order written
    rat = app.state.yarats.rats.get(rat_id).rat
    assert (rat.irat_questions, rat.trat_questions) == (["q01", "q02", "q04"], ["q01", "q03", "q04"])
    assert [w for _, w in rat.all()] == ["both", "irat", "trat", "both"]

    md = c.get(f"/rats/{rat_id}/markdown").text                       # kept in Markdown, both ways
    assert "## Question **2**: $x^2$ is {iRAT only}" in md and "## Question **3**: $x^3$ is {tRAT only}" in md
    other = new_rat(c)
    r = c.post(f"/rats/{other}/import", files={"files": ("rat.md", md.encode(), "text/markdown")})
    assert r.status_code in (200, 303)
    assert [q["where"] for q in c.get(f"/api/rats/{other}").json()["questions"]] == WHERE

    everyone = dict(doc, revision=saved["revision"])                  # the iRAT needs a question
    everyone["questions"] = [dict(q, where="trat") for q in doc["questions"]]
    assert c.put(f"/api/rats/{rat_id}", json=everyone).status_code == 422
    none_on_trat = dict(doc, revision=saved["revision"],
                        questions=[dict(q, where="irat") for q in doc["questions"]])
    probs = c.put(f"/api/rats/{rat_id}", json=none_on_trat).json()["problems"]
    assert [(p["q"], p["field"]) for p in probs] == [(None, "trat")] and "on the left" in probs[0]["text"]

    again = c.put(f"/api/rats/{rat_id}", json=dict(doc, revision=saved["revision"] + 1)).json()
    assert again["problems"] == []
    off = c.put(f"/api/rats/{rat_id}", json=dict(doc, revision=again["revision"], team_rat={"has": False}))
    probs = off.json()["problems"]                                    # no tRAT: a tRAT-only question is wrong
    assert [(p["q"], p["field"]) for p in probs] == [(3, "where")] and off.json()["has_trat"] is False
    md = c.get(f"/rats/{rat_id}/markdown").text                       # no tRAT: no {iRAT only}
    assert "team_rat: no\n---" in md and "{iRAT only}" not in md and "{tRAT only}" in md

    copied = c.post(f"/courses/{COURSE}/rats/copy", data={"source": rat_id}, follow_redirects=False)
    copy_id = copied.headers["location"].split("/")[2]                # a copy keeps where each one is,
    copy = c.get(f"/api/rats/{copy_id}").json()                       # and that it has no tRAT
    assert [q["where"] for q in copy["questions"]] == WHERE and copy["has_trat"] is False

    imported = new_rat(c)                                             # every question {iRAT only}: no tRAT
    only = "".join(f"## Q{i} {{iRAT only}}\n- [x] a\n- [ ] b\n" for i in (1, 2))
    c.post(f"/rats/{imported}/import", files={"files": ("rat.md", only.encode(), "text/markdown")})
    back = c.get(f"/api/rats/{imported}").json()
    assert back["has_trat"] is False and [q["where"] for q in back["questions"]] == ["both", "both"]


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_a_trat_question_is_only_on_the_team_sheets(site):
    c, store, app = site["admin"], site["store"], site["app"]
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1")])
    rat_id = new_rat(c)
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), 3)
    doc["questions"][1]["where"], doc["questions"][2]["where"] = "irat", "trat"
    c.put(f"/api/rats/{rat_id}", json=doc)
    c.post(f"/rats/{rat_id}/build")
    build = store.builds(rat_id)[0]["id"]
    assert app.state.yarats.builds.wait(build) == "done"
    tex = (app.state.yarats.builds.folder / str(build) / "sheets.tex").read_text()
    team, student = tex.split(r"\begin{iratsheet}", 1)
    assert "$x^1$" in team and "$x^3$" in team and "$x^2$" not in team
    assert "$x^1$" in student and "$x^2$" in student and "$x^3$" not in student
    fixed = c.get(f"/api/rats/{rat_id}").json()                       # built: where can't change
    moved = dict(fixed, questions=[dict(q, where="both") for q in fixed["questions"]])
    assert c.put(f"/api/rats/{rat_id}", json=moved).status_code == 409


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_a_formula_cant_read_the_servers_files(site, tmp_path):
    """Math goes to pdflatex, which would \\input any file it can read: a formula with a
    command the sheets don't allow is a problem in the editor and is printed as text."""
    import pypdfium2
    c, app = site["admin"], site["app"]
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    rat_id = new_rat(c)
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), 3)
    doc["questions"][1]["text"] = f"What is $\\input{{{secret}}}$?"
    doc["questions"][2]["options"][0]["text"] = r"$\begin{filecontents}{x.tex}$"
    problems = c.put(f"/api/rats/{rat_id}", json=doc).json()["problems"]
    assert [(p["q"], p["field"]) for p in problems] == [(2, "text"), (3, "text")]
    assert "\\input" in problems[0]["text"] and "\\begin{filecontents}" in problems[1]["text"]
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert out["ok"]
    pdf = pypdfium2.PdfDocument(app.state.yarats.builds.preview_pdf(rat_id))
    text = "".join(page.get_textpage().get_text_range() for page in pdf)
    assert "TOPSECRET" not in text and "input" in text                  # the formula, as text


def test_the_preview_has_the_team_sheet_too(site):
    c, app = site["admin"], site["app"]
    rat_id = new_rat(c)
    doc = filled(c.get(f"/api/rats/{rat_id}").json(), 3)
    doc["questions"][1]["where"] = "trat"                              # question 2: on the team sheet only
    c.put(f"/api/rats/{rat_id}", json=doc)
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert out["ok"] and out["pages"] == 1 and out["team_pages"] == 1 and out["team_length"] == "1 page"
    assert "one A4 sheet" in out["length"]
    pdf = app.state.yarats.builds.preview_pdf(rat_id)
    from yarats.scan.pdf import page_count
    assert page_count(pdf) == 3                                 # the iRAT sheet, its back, the team sheet

    broken = filled(c.get(f"/api/rats/{rat_id}").json(), 3)            # an error only the team sheet has
    broken["questions"][1].update(where="trat", text=r"What is $\blueA{x}$?")
    c.put(f"/api/rats/{rat_id}", json=broken)
    out = c.post(f"/rats/{rat_id}/preview").json()
    assert not out["ok"] and out["question"] == 2                      # its number in the editor

    c.put(f"/api/rats/{rat_id}", json=dict(filled(c.get(f"/api/rats/{rat_id}").json(), 3),
                                           team_rat={"has": False}))
    out = c.post(f"/rats/{rat_id}/preview").json()                     # no tRAT: the iRAT sheet alone
    assert out["ok"] and "team_pages" not in out and page_count(pdf) <= 2
