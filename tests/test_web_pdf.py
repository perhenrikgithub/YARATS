"""The website with scanned PDFs: upload, sections, review queue, accept, pages
nobody could identify, students without a sheet, a sheet scanned again."""
import json
import shutil

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("fastapi")
pytest.importorskip("pypdfium2")
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from fastapi.testclient import TestClient

from yarats.canvas import scores_from_results
from yarats.web.app import create_app

from . import scan_sim as sim
from .conftest import sign_in

COURSE = "test"                    # the filled RAT's file names course code TEST, no semester


@pytest.fixture
def env(built_class, tmp_path):
    res, filled_rat = built_class, built_class["rat"]
    key = json.loads(res["key"].read_text())

    def make_app(role="ta"):
        client = TestClient(create_app(tmp_path / "data", rat_path=filled_rat, key_path=res["key"]))
        sign_in(client, f"{role}@example.com", course=COURSE, role=role)
        return client

    rng = np.random.default_rng(11)

    def front(i, **marks):
        """Student i's sheet front, filled in; marks: change_rows, skip_rows, or blank=True."""
        img = sim.render_page(res["pdf"], 2 * i + 1)
        blank = marks.pop("blank", False)
        counts = [len(q["options"]) for q in key["sheets"][i]["questions"]]
        expected = {} if blank else sim.answer_sheet(img, counts, rng, **marks)
        return img, expected

    def pdf(*pages):
        return sim.scanner_pdf([sim.scanner_image(p, rng, angle=float(rng.uniform(-1, 1))) for p in pages])

    return {"make_app": make_app, "key": key, "rat_path": filled_rat, "front": front, "pdf": pdf,
            "rat": key["rat_id"],
            "back": lambda: sim.render_page(res["pdf"], 2), "scans": tmp_path / "data" / "scans"}


def upload(client, data, name="scan.pdf"):
    r = client.post(f"/courses/{COURSE}/uploads", files=[("files", (name, data, "application/pdf"))],
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/uploads?ids="), r.headers
    uid = int(r.headers["location"].split("=")[1].split("&")[0])
    assert client.app.state.yarats.uploads.wait(uid) == "done"
    return uid


def state(client, sid):
    return client.get(f"/api/sheet/{sid}").json()


def progress(client, rat_id):
    sheets = client.app.state.yarats.rats.get(rat_id).sheets
    return sheets.progress(sheets.states())


def test_upload_review_and_accept(env):
    c, key = env["make_app"](), env["key"]
    sids = [s["sheet_id"] for s in key["sheets"]]
    clean, flagged = env["front"](0), env["front"](1, change_rows=(4,))
    blank, noqr = env["front"](2, blank=True), env["front"](3)
    sim.blank_qr(noqr[0])
    upload(c, env["pdf"](clean[0], env["back"](), flagged[0], blank[0], noqr[0]))

    s0, s1, s2, s3 = (state(c, sid) for sid in sids)
    assert (s0["section"], s0["status"], s0["status_label"]) == ("clean", "done", "Clean")
    assert [r["final"] for r in s0["rows"]] == [clean[1][p] for p in sorted(clean[1])]
    assert (s1["section"], s1["status"], s1["pending"]) == ("flagged", "needs_ta", [4])
    assert (s2["section"], s2["status"], s2["points"], s2["blank"]) == ("blank", "done", 0, True)
    assert all(r["final"] == "blank" for r in s2["rows"])
    assert (s3["section"], s3["status"]) == ("not_scanned", "not_scanned")
    assert s1["image"] and c.get(s1["image"]).status_code == 200
    p = progress(c, env["rat"])
    assert (p["finished"], p["expected"], p["flagged"], p["flagged_left"]) == (2, 4, 1, 1)

    page = c.get(f"/rats/{env['rat']}").text
    assert "Start review (1 flagged sheet)" in page and "Couldn't read" in page
    assert "without a sheet (back sides)" in page
    for url in (f"/courses/{COURSE}", "/help/scanning", "/uploads", f"/review/{sids[0]}",
                f"/rats/{env['rat']}/export.csv"):
        assert c.get(url).status_code == 200, url

    # the review queue: the flagged sheet, answer its row, accept; the images stay
    r = c.get(f"/rats/{env['rat']}/review", follow_redirects=False)
    assert r.headers["location"] == f"/review/{sids[1]}"
    assert "Flagged sheet 1 of 1" in c.get(r.headers["location"]).text
    early = c.post(f"/api/sheet/{sids[1]}/accept").json()
    assert early["ok"] is False and early["pending"] == [4]
    c.post(f"/api/sheet/{sids[1]}/answer", json={"position": 4, "value": "B"})
    done = c.post(f"/api/sheet/{sids[1]}/accept").json()
    assert (done["status"], done["status_label"], done["section"]) == ("done", "Accepted", "flagged")
    assert list(env["scans"].glob(f"{sids[1]}-*.jpg")), "a scanned page keeps its images until the RAT closes"
    assert c.get(f"/rats/{env['rat']}/review", follow_redirects=False).headers["location"] == \
        f"/rats/{env['rat']}?reviewed=1"
    assert "All flagged sheets are done" in c.get(f"/rats/{env['rat']}?reviewed=1").text

    # the page without a readable QR code: a TA says whose it is, and it is read again
    store = c.app.state.yarats.store
    [unreadable] = store.pages("unreadable")
    r = c.post(f"/pages/{unreadable['id']}/assign", data={"sheet_id": sids[3]}, follow_redirects=False)
    assert r.headers["location"] == f"/review/{sids[3]}"
    s3 = state(c, sids[3])
    assert (s3["section"], s3["status"]) == ("clean", "done")
    assert [r["final"] for r in s3["rows"]] == [noqr[1][p] for p in sorted(noqr[1])]
    assert progress(c, env["rat"])["finished"] == 4
    assert "Couldn't read" not in c.get(f"/rats/{env['rat']}").text

    # a restart keeps the images of scanned pages (they go when the RAT is closed)
    c2 = env["make_app"]()
    assert state(c2, sids[0])["image"] and list(env["scans"].glob(f"{sids[0]}-*.jpg"))


def test_students_without_a_sheet(env, tmp_path):
    c, key = env["make_app"](), env["key"]
    sids = [s["sheet_id"] for s in key["sheets"]]
    upload(c, env["pdf"](env["front"](0)[0]))

    r = c.post(f"/sheet/{sids[1]}/no-sheet", data={"kind": "zero"}, follow_redirects=False)
    assert r.status_code == 303
    c.post(f"/sheet/{sids[2]}/no-sheet", data={"kind": "score", "points": "9"})
    assert c.post(f"/sheet/{sids[3]}/no-sheet", data={"kind": "score", "points": "99"}).status_code == 422
    assert c.post(f"/sheet/{sids[0]}/no-sheet", data={"kind": "zero"}).status_code == 409    # scanned

    s1, s2 = state(c, sids[1]), state(c, sids[2])
    assert (s1["section"], s1["status"], s1["points"]) == ("no_sheet", "done", 0)
    assert s1["status_label"] == "No sheet: 0"
    assert (s2["section"], s2["points"], s2["no_sheet"]) == ("no_sheet", 9, {"kind": "score", "points": 9})
    assert progress(c, env["rat"])["finished"] == 3
    csv = c.get(f"/rats/{env['rat']}/export.csv").text
    assert "No sheet: 0" in csv and ",9," in csv
    (tmp_path / "scores.csv").write_text(csv, encoding="utf-8")
    ids = [s["student"]["id"] for s in env["key"]["sheets"]]          # what the Canvas step reads
    scores = scores_from_results(tmp_path / "scores.csv", 100)
    assert len(scores) == 3 and (scores[ids[1]], scores[ids[2]]) == (0.0, 9 / 14 * 100)   # the 3 finished

    c.post(f"/sheet/{sids[2]}/no-sheet/undo")
    assert state(c, sids[2])["section"] == "not_scanned"

    # the sheet turns up after all: the scan takes over from "Marked 0"
    upload(c, env["pdf"](env["front"](1)[0]), "late.pdf")
    s1 = state(c, sids[1])
    assert s1["section"] == "clean" and s1["no_sheet"] is None
    changes = c.app.state.yarats.store.changes(sids[1])
    assert any(ch["new"] == "no-sheet mark replaced by a scan" for ch in changes)


def test_sheet_scanned_again(env):
    c, key = env["make_app"](), env["key"]
    sid = key["sheets"][0]["sheet_id"]
    img, expected = env["front"](0)
    upload(c, env["pdf"](img))
    upload(c, env["pdf"](img), "again.pdf")                     # the same stack twice: nothing changes
    store = c.app.state.yarats.store
    assert [p["outcome"] for p in store.pages()] == ["sheet", "duplicate"]
    assert state(c, sid)["status"] == "done"

    # the same sheet, now with row 2 changed (an extra X and letter): only row 2 goes to the TA
    sim.cross(img, 2, ("ABCDE".index(expected[2]) + 1) % len(key["sheets"][0]["questions"][1]["options"]))
    upload(c, env["pdf"](img), "third.pdf")
    s = state(c, sid)
    assert s["section"] == "flagged" and s["pending"] == [2]
    assert s["rows"][1]["reason"] == "multiple"
    assert [r["final"] for r in s["rows"] if r["position"] != 2] == \
        [expected[p] for p in sorted(expected) if p != 2]


def test_bad_uploads(env):
    c = env["make_app"]()
    r = c.post(f"/courses/{COURSE}/uploads", files=[("files", ("notes.txt", b"hello", "text/plain"))],
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/courses/{COURSE}"
    assert "not a PDF" in c.get(r.headers["location"]).text      # the message, from the session once
    assert "not a PDF" not in c.get(f"/courses/{COURSE}").text
    assert "Forged" not in c.get(f"/courses/{COURSE}?error=Forged").text     # an address puts no words there


def test_two_rats_in_one_upload_and_closing(env, tmp_path, roster):
    """One stack with sheets of two RATs: each goes to its RAT. Closing a RAT deletes
    its images (and the upload's PDF once no open RAT is in it); a sheet of a closed
    RAT scanned later is set aside."""
    from yarats.build_sheets import build
    c = env["make_app"]("admin")
    data = json.loads(env["rat_path"].read_text())
    data["rat"]["id"], data["rat"]["title"] = "test-rat-2", "Test RAT 2"
    (tmp_path / "rat2.json").write_text(json.dumps(data))
    res2 = build(tmp_path / "rat2.json", roster, tmp_path / "out2")
    c.app.state.yarats.rats.import_files(tmp_path / "rat2.json", res2["key"])
    key2 = json.loads(res2["key"].read_text())

    other = sim.render_page(res2["pdf"], 1)
    sim.answer_sheet(other, [len(q["options"]) for q in key2["sheets"][0]["questions"]],
                     np.random.default_rng(5))
    uid = upload(c, env["pdf"](env["front"](0)[0], other))
    assert sorted(c.get(f"/api/uploads?ids={uid}").json()[0]["rats"]) == ["test-rat", "test-rat-2"]
    assert state(c, key2["sheets"][0]["sheet_id"])["section"] == "clean"
    assert progress(c, "test-rat-2")["finished"] == 1 and progress(c, "test-rat")["finished"] == 1
    start = c.get(f"/courses/{COURSE}").text
    assert "Test RAT 2" in start and "Test RAT" in start

    assert c.post("/rats/test-rat-2/close").status_code == 409            # sheets not finished yet
    for sheet in key2["sheets"][1:]:
        c.post(f"/sheet/{sheet['sheet_id']}/no-sheet", data={"kind": "absent"})
    r = c.post("/rats/test-rat-2/close", follow_redirects=False)
    assert r.status_code == 303
    assert c.app.state.yarats.rats.get("test-rat-2").state == "closed"
    assert not list(env["scans"].glob(f"{key2['sheets'][0]['sheet_id']}-*.jpg"))
    assert list(env["scans"].glob(f"{env['key']['sheets'][0]['sheet_id']}-*.jpg"))    # the open RAT's stay
    pdf = tmp_path / "data" / "uploads" / f"{uid}.pdf"
    assert pdf.exists()                                       # test-rat is still open and in this upload
    s = state(c, key2["sheets"][0]["sheet_id"])
    assert s["image"] is None and s["overlay"] is None                 # images gone
    assert s["status"] == "done" and all(r["final"] for r in s["rows"])  # answers and score stay
    assert "This RAT is closed" in c.get("/rats/test-rat-2").text
    assert c.post("/rats/test-rat-2/close").status_code == 409

    late = sim.render_page(res2["pdf"], 3)
    upload(c, env["pdf"](late), "late.pdf")
    [unknown] = c.app.state.yarats.store.pages("unknown")
    assert "closed" in unknown["message"]

    for sheet in env["key"]["sheets"]:
        c.post(f"/sheet/{sheet['sheet_id']}/no-sheet", data={"kind": "absent"})   # 409 for the scanned one
    assert c.post("/rats/test-rat/close", follow_redirects=False).status_code == 303
    assert not pdf.exists()                                   # nothing open left in the first upload


def test_two_tas_review_different_sheets(env):
    """A flagged sheet open in one TA's review screen is skipped by the other's
    "next sheet"; opening it anyway shows who has it."""
    ta1 = env["make_app"]()
    ta2 = TestClient(ta1.app)
    sign_in(ta2, "second.ta@example.com", course=COURSE)
    sids = [s["sheet_id"] for s in env["key"]["sheets"]]
    upload(ta1, env["pdf"](env["front"](0, change_rows=(2,))[0], env["front"](1, change_rows=(3,))[0]))
    first, second = (ta1.app.state.yarats.rats.get(env["rat"]).sheets.flagged_order(
        ta1.app.state.yarats.rats.get(env["rat"]).sheets.states()))
    assert {first, second} == set(sids[:2])

    r1 = ta1.get(f"/rats/{env['rat']}/review", follow_redirects=False)
    assert r1.headers["location"] == f"/review/{first}"
    assert "has this sheet open" not in ta1.get(r1.headers["location"]).text      # ta1 now holds it
    r2 = ta2.get(f"/rats/{env['rat']}/review", follow_redirects=False)
    assert r2.headers["location"] == f"/review/{second}"                          # skips ta1's sheet
    page = ta2.get(f"/review/{first}").text
    assert "Ta has this sheet open" in page

    ta1.post(f"/api/sheet/{first}/answer", json={"position": 2, "value": "A"})
    assert ta1.post(f"/api/sheet/{first}/accept").json()["status"] == "done"
    assert first not in ta1.app.state.yarats.store.holds()                         # accepting ends the hold
    ta2.get(f"/review/{second}")
    r1 = ta1.get(f"/rats/{env['rat']}/review?after={first}", follow_redirects=False)
    assert r1.headers["location"] == f"/review/{second}"          # only one left: offered even though held


def test_an_upload_without_sheets_of_the_course(env):
    """A PDF with no sheet of the course stays on the reading page and says what it held."""
    c = env["make_app"]()
    uid = upload(c, env["pdf"](env["back"](), env["back"]()))
    u = c.get(f"/api/uploads?ids={uid}").json()[0]
    assert (u["state"], u["rats"], u["set_aside"]) == ("done", [], 0)  # nothing to go to: the page stays
    page = c.get(f"/uploads?ids={uid}").text
    assert "No sheets of TEST" in page and "2 pages have no YARATS sheet" in page
    assert f'href="/courses/{COURSE}"' in page        # back to the course, not the list

    uid = upload(c, env["pdf"](env["front"](0)[0], env["back"]()))
    page = c.get(f"/uploads?ids={uid}").text
    assert "1 sheet</b> of" in page and "1 back side" in page and "No sheets of" not in page


def test_deleting_a_course_waits_a_day(env):
    from yarats.web.db import now
    c = env["make_app"]()
    upload(c, env["pdf"](env["front"](0)[0], env["back"]()))
    app = c.app.state.yarats
    store, data = app.store, env["scans"].parent
    assert any(env["scans"].iterdir()) and any((data / "uploads").glob("*.pdf"))

    assert c.post(f"/courses/{COURSE}/delete").status_code == 404     # a TA: not even shown
    root = env["make_app"]()
    sign_in(root, "root@example.com", site_admin=True)
    assert "Delete in 24" in root.get(f"/courses/{COURSE}").text
    assert root.post(f"/courses/{COURSE}/delete", follow_redirects=False).status_code == 303
    assert store.course(COURSE)["end_action"] == "delete" and store.course(COURSE)["end_at"] > now()
    page = c.get(f"/courses/{COURSE}").text
    assert "will be deleted" in page and "Keep the course" not in page   # the TA sees it; can't undo it
    assert app.courses.run_due() == []                                  # not yet: a day from now

    assert root.post(f"/courses/{COURSE}/keep").status_code == 200
    assert store.course(COURSE)["end_at"] is None
    root.post(f"/courses/{COURSE}/delete")
    store.update_course(COURSE, end_at="2000-01-01T00:00:00+00:00")    # the day has gone
    assert app.courses.run_due() == [(COURSE, "delete")]
    assert store.course(COURSE) is None and app.rats.get(env["rat"]) is None
    assert store.user_by_email("ta@example.com") is None                # left with no course: deleted
    assert store.uploads() == [] and store.enrollments(COURSE) == {}
    assert not any(env["scans"].iterdir()) and not any((data / "uploads").glob("*.pdf"))
    assert c.get(f"/courses/{COURSE}", follow_redirects=False).status_code == 303   # signed out
    assert root.get(f"/courses/{COURSE}").status_code == 404


def test_archiving_keeps_the_questions(env):
    """Archived: the RATs stay, read-only; the students' sheets, scans and scores go."""
    from yarats.web.db import now
    c = env["make_app"]()
    upload(c, env["pdf"](env["front"](0)[0], env["back"]()))
    app = c.app.state.yarats
    store, data = app.store, env["scans"].parent

    assert c.post(f"/courses/{COURSE}/archive").status_code == 403          # a TA can't
    admin = env["make_app"]("admin")
    page = admin.get(f"/courses/{COURSE}").text
    assert "Archive in 24" in page and "Delete in 24" not in page             # deleting: site admins
    assert 'data-dialog="course-settings"' in page                          # in the settings (cogwheel)
    assert 'data-dialog="course-settings"' not in c.get(f"/courses/{COURSE}").text   # not for a TA
    assert "1 RAT not closed yet" in page and f"/courses/{COURSE}/scores.csv" in page
    admin.post(f"/courses/{COURSE}/archive")
    assert store.course(COURSE)["end_action"] == "archive" and store.course(COURSE)["end_at"] > now()
    assert "will be archived" in c.get(f"/courses/{COURSE}").text
    store.update_course(COURSE, end_at="2000-01-01T00:00:00+00:00")
    assert app.courses.run_due() == [(COURSE, "archive")]

    course = store.course(COURSE)
    assert course["archived_at"] and course["end_at"] is None
    view = app.rats.get(env["rat"])
    questions = len(env["key"]["sheets"][0]["questions"])
    assert view.state == "archived" and len(view.rat.irat_questions) == questions             # kept
    assert view.key.sheets == [] and store.enrollments(COURSE) == {} and store.uploads() == []
    assert not any(env["scans"].iterdir()) and not any((data / "uploads").glob("*.pdf"))

    assert store.user_by_email("ta@example.com") is None                    # the TA is off it, and deleted
    assert c.get("/", follow_redirects=False).status_code == 303           # signed out
    home = admin.get("/").text                                              # its admin keeps it
    assert "Archived courses (1)" in home and "coursecard" not in home
    page = admin.get(f"/courses/{COURSE}").text
    assert "Archived" in page and "Upload scans" not in page and f'href="/rats/{env["rat"]}"' in page
    questions = admin.get(f"/rats/{env['rat']}").text
    assert "read-only" in questions and "circle-check" in questions
    scan = env["pdf"](env["front"](1)[0])
    assert admin.post(f"/courses/{COURSE}/uploads", files=[("files", ("s.pdf", scan, "application/pdf"))],
                      follow_redirects=False).status_code == 409              # read-only
    assert admin.post(f"/courses/{COURSE}/archive").status_code == 409


def test_give_0_to_all_students_without_a_sheet(env):
    c = env["make_app"]()
    upload(c, env["pdf"](env["front"](0)[0]))
    page = c.get(f"/rats/{env['rat']}").text
    assert "Give 0 to all 3" in page
    r = c.post(f"/rats/{env['rat']}/no-sheet/all", follow_redirects=False)
    assert r.status_code == 303
    states = [state(c, s["sheet_id"]) for s in env["key"]["sheets"]]
    assert [s["status_label"] for s in states[1:]] == ["No sheet: 0"] * 3
    assert states[0]["section"] != "no_sheet"                                   # the scanned one is untouched
    assert "Give 0 to all" not in c.get(f"/rats/{env['rat']}").text
