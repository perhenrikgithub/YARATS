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

from yarats.web.app import create_app

from . import photo_sim as sim

CODE = "test-code-123"


@pytest.fixture
def env(filled_rat, roster, tmp_path):
    from yarats.build_sheets import build
    res = build(filled_rat, roster, tmp_path / "out")
    key = json.loads(res["key"].read_text())

    def make_app():
        app = create_app(filled_rat, res["key"], tmp_path / "data", token=CODE)
        client = TestClient(app)
        client.get(f"/?t={CODE}")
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

    return {"make_app": make_app, "key": key, "front": front, "pdf": pdf,
            "back": lambda: sim.render_page(res["pdf"], 2), "scans": tmp_path / "data" / "scans"}


def upload(client, data, name="scan.pdf"):
    r = client.post("/uploads", files=[("files", (name, data, "application/pdf"))], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/uploads?ids="), r.headers
    uid = int(r.headers["location"].split("=")[1].split("&")[0])
    assert client.app.state.yarats.uploads.wait(uid) == "done"
    return uid


def state(client, sid):
    return client.get(f"/api/sheet/{sid}").json()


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
    assert s1["from_pdf"] and s1["image"] and c.get(s1["image"]).status_code == 200
    p = c.get("/api/progress").json()
    assert (p["finished"], p["expected"], p["flagged"], p["flagged_left"]) == (2, 4, 1, 1)

    page = c.get("/sheets").text
    assert "Review 1 flagged sheet" in page and "Couldn't read" in page
    assert "without a sheet (back sides)" in page
    for url in ("/", "/help/scanning", "/uploads", f"/review/{sids[0]}"):
        assert c.get(url).status_code == 200, url

    # the review queue: the flagged sheet, answer its row, accept; the images stay
    r = c.get("/review", follow_redirects=False)
    assert r.headers["location"] == f"/review/{sids[1]}"
    assert "Flagged sheet 1 of 1" in c.get(r.headers["location"]).text
    early = c.post(f"/api/sheet/{sids[1]}/confirm").json()
    assert early["ok"] is False and early["pending"] == [4]
    c.post(f"/api/sheet/{sids[1]}/answer", json={"position": 4, "value": "B"})
    done = c.post(f"/api/sheet/{sids[1]}/confirm").json()
    assert (done["status"], done["status_label"], done["section"]) == ("done", "Accepted", "flagged")
    assert list(env["scans"].glob(f"{sids[1]}-*.jpg")), "a scanned page keeps its images until the RAT closes"
    assert c.get("/review", follow_redirects=False).headers["location"] == "/sheets?reviewed=1"
    assert "All flagged sheets are done" in c.get("/sheets?reviewed=1").text

    # the page without a readable QR code: a TA says whose it is, and it is read again
    store = c.app.state.yarats.store
    [unreadable] = store.pages("unreadable")
    r = c.post(f"/pages/{unreadable['id']}/assign", data={"sheet_id": sids[3]}, follow_redirects=False)
    assert r.headers["location"] == f"/review/{sids[3]}"
    s3 = state(c, sids[3])
    assert (s3["section"], s3["status"]) == ("clean", "done")
    assert [r["final"] for r in s3["rows"]] == [noqr[1][p] for p in sorted(noqr[1])]
    assert c.get("/api/progress").json()["finished"] == 4
    assert "Couldn't read" not in c.get("/sheets").text

    # a restart keeps the images of scanned pages (only phone photos go on confirm)
    c2 = env["make_app"]()
    assert state(c2, sids[0])["image"] and list(env["scans"].glob(f"{sids[0]}-*.jpg"))


def test_students_without_a_sheet(env):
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
    assert s1["status_label"] == "Marked 0"
    assert (s2["section"], s2["points"], s2["no_sheet"]) == ("no_sheet", 9, {"kind": "score", "points": 9})
    assert c.get("/api/progress").json()["finished"] == 3
    csv = c.get("/export.csv").text
    assert "Marked 0" in csv and ",9," in csv

    c.post(f"/sheet/{sids[2]}/no-sheet/undo")
    assert state(c, sids[2])["section"] == "not_scanned"

    # the sheet turns up after all: the scan takes over from "Marked 0"
    upload(c, env["pdf"](env["front"](1)[0]), "late.pdf")
    s1 = state(c, sids[1])
    assert s1["section"] == "clean" and s1["no_sheet"] is None
    assert any("no-sheet mark replaced by a scan" == ch["new"] for ch in c.app.state.store.changes(sids[1]))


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
    r = c.post("/uploads", files=[("files", ("notes.txt", b"hello", "text/plain"))], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/?error=")
    assert "not a PDF" in c.get(r.headers["location"]).text
