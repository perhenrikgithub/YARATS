"""Running a course in the site: the roster from Canvas, building a RAT's sheets
(and those of late joiners), and scanning sheets built there."""
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("fastapi")
pytest.importorskip("pypdfium2")
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from fastapi.testclient import TestClient

from yarats.ratfile import load_rat
from yarats.web.app import create_app

from . import scan_sim as sim
from .conftest import sign_in

GROUPS = Path(__file__).parent / "fixtures" / "canvas" / "groups.csv"


@pytest.fixture
def site(tmp_path):
    app = create_app(tmp_path / "data")
    app.state.yarats.store.add_course("ttm4100-2027v", "TTM4100", "2027V", "Kommunikasjon")
    admin = TestClient(app)
    sign_in(admin, "boss@example.com", course="ttm4100-2027v", role="admin")
    return {"app": app, "admin": admin, "tmp": tmp_path}


def add_rat(app, path: Path) -> None:
    """A RAT from its file, as a draft in the course (what the editor would have made)."""
    app.state.yarats.rats.import_rat(load_rat(path), json.loads(path.read_text()), "ttm4100-2027v")


def roster(client, content: bytes, name="groups.csv"):
    r = client.post("/courses/ttm4100-2027v/students/preview", files={"roster": (name, content)})
    token = re.search(r'name="token" value="([^"]+)"', r.text)
    return r, token and token.group(1)


def test_roster_from_canvas(site):
    c, store = site["admin"], site["app"].state.yarats.store
    r, token = roster(c, GROUPS.read_bytes())
    assert r.status_code == 200 and "4 students in 2 teams" in r.text and "4 new" in r.text
    assert "1 without a team" in r.text and "Jonas Lie" in r.text
    assert store.enrollments("ttm4100-2027v") == {}                     # nothing saved yet
    assert c.post("/courses/ttm4100-2027v/students/apply", data={"token": token},
                  follow_redirects=False).status_code == 303
    now = store.enrollments("ttm4100-2027v")
    assert {r["name"]: r["team"] for r in now.values()} == {
        "Kari Nordmann": "2", "Øystein Ås": "2", "Ingrid Bakke": "10", "Jonas Lie": None}
    assert now["501"]["login"] == "karinor"
    assert c.post("/courses/ttm4100-2027v/students/apply", data={"token": token}).status_code == 410  # used

    # a week later: Ingrid changes team, Øystein has left, a new student joins
    lines = GROUPS.read_text(encoding="utf-8").splitlines()
    changed = "\n".join([lines[0], lines[1], lines[3].replace("Team 10", "Team 3"), lines[4],
                         '"Ny, Nils",505,nilsny@example.no,TTM0000-26H,Team 3,9003']).encode()
    r, token = roster(c, changed)
    assert "1 new" in r.text and "Nils Ny" in r.text
    assert "1 change team" in r.text and "Ingrid Bakke (10 → 3)" in r.text
    assert "1 not in the file" in r.text and "Øystein Ås" in r.text
    c.post("/courses/ttm4100-2027v/students/apply", data={"token": token})
    now = store.enrollments("ttm4100-2027v")
    assert not now["502"]["active"] and now["503"]["team"] == "3" and now["505"]["active"]
    assert "left the course" in c.get("/courses/ttm4100-2027v/students").text

    bad, _ = roster(c, b"name,email\nx,y\n", "notcanvas.csv")
    assert bad.status_code == 422 and "not a Canvas group roster" in bad.text
    ta = TestClient(site["app"])
    sign_in(ta, "ta@example.com", course="ttm4100-2027v")
    assert ta.get("/courses/ttm4100-2027v/students").status_code == 403


def test_a_new_course_leads_its_admin_through_setting_it_up(site, filled_rat):
    c, app = site["admin"], site["app"]
    page = c.get("/courses/ttm4100-2027v").text
    assert "Set up the course" in page
    assert 'href="/courses/ttm4100-2027v/students"' in page and "Add the roster" in page
    assert "Add TAs" in page and "Optional" in page and "Make the first RAT" in page
    assert 'aria-current="step"' in page.split("Add the roster")[0].rsplit("<li", 1)[1]   # the roster first
    assert "No roster yet" in c.get("/").text                                  # and on the home page

    ta = TestClient(app)
    sign_in(ta, "ta@example.com", course="ttm4100-2027v")
    assert "Set up the course" not in ta.get("/courses/ttm4100-2027v").text   # admins only

    r, token = roster(c, GROUPS.read_bytes())
    c.post("/courses/ttm4100-2027v/students/apply", data={"token": token})
    page = c.get("/courses/ttm4100-2027v").text
    assert "Set up the course" in page and "4 students in 2 teams" in page and "1 TA" in page
    assert "No roster yet" not in c.get("/").text
    add_rat(app, filled_rat)                                                    # a RAT: set up, the card goes
    assert "Set up the course" not in c.get("/courses/ttm4100-2027v").text


def test_a_course_admin_lands_on_the_course_they_create(site):
    r = site["admin"].post("/admin/courses", data={"code": "TTM4200", "semester": "2027V"},
                           follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/courses/ttm4200-2027v"
    assert "Set up the course" in site["admin"].get(r.headers["location"]).text


def test_a_build_shows_how_far_it_is(site, filled_rat, monkeypatch):
    """While pdflatex runs, the RAT's page says how many sheets are done (Builds.progress,
    fed by the line pdflatex writes after each sheet); once built, nothing is left of it."""
    import yarats.web.builds as builds_module
    c, app = site["admin"], site["app"]
    store, builds = app.state.yarats.store, app.state.yarats.builds
    _, token = roster(c, GROUPS.read_bytes())
    c.post("/courses/ttm4100-2027v/students/apply", data={"token": token})
    add_rat(app, filled_rat)
    watcher = TestClient(app)                                   # looks at the page from the build's thread
    sign_in(watcher, "boss@example.com", course="ttm4100-2027v", role="admin")
    seen, pages, real = [], {}, builds_module.compile_pdf

    def compile_and_look(tex, background=False, progress=None):
        def step(done):
            progress(done)
            seen.append(builds.progress(store.builds("test-rat")[0]["id"]))
            if done == 2:
                pages[2] = watcher.get("/rats/test-rat").text
        return real(tex, background=background, progress=step)

    monkeypatch.setattr(builds_module, "compile_pdf", compile_and_look)
    c.post("/rats/test-rat/build")
    [build] = store.builds("test-rat")
    assert builds.wait(build["id"]) == "done", store.build(build["id"])["error"]
    total = seen[0]["total"]
    assert total >= 4                                           # 4 students (and their teams' sheets)
    assert [p["done"] for p in seen] == list(range(1, total + 1)) and seen[-1]["percent"] == 100
    assert f"Building the sheets: <b>2 of {total}</b> done" in pages[2]
    assert f'<progress max="{total}" value="2">' in pages[2]
    assert builds.progress(build["id"]) is None and "Building the sheets" not in c.get("/rats/test-rat").text


def test_build_sheets_in_the_site_and_scan_them(site, filled_rat):
    c, app = site["admin"], site["app"]
    store, builds = app.state.yarats.store, app.state.yarats.builds
    _, token = roster(c, GROUPS.read_bytes())
    c.post("/courses/ttm4100-2027v/students/apply", data={"token": token})

    add_rat(app, filled_rat)
    page = c.get("/rats/test-rat").text
    assert "build sheets for 4 students" in page
    assert c.post("/rats/test-rat/build", follow_redirects=False).status_code == 303
    [build] = store.builds("test-rat")
    assert builds.wait(build["id"]) == "done", store.build(build["id"])["error"]

    view = app.state.yarats.rats.get("test-rat")
    assert view.state == "printed" and len(view.key.sheets) == 4
    assert [s.student.name for s in view.key.sheets][:2] == ["Kari Nordmann", "Øystein Ås"]   # team 2 first
    ta = TestClient(app)
    sign_in(ta, "ta@example.com", course="ttm4100-2027v")
    pdf = ta.get(f"/builds/{build['id']}/sheets.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "Download the sheets (PDF)" in c.get("/rats/test-rat").text

    # a sheet from that PDF, filled in and scanned, is read in the site
    path = app.state.yarats.builds.pdf(build["id"])
    first = sim.fronts(path)[0]
    assert first == 3                                       # after team 2's tRAT sheet (pages 1-2)
    front = sim.render_page(path, first)
    expected = sim.answer_sheet(front, view.key.sheets[0].option_counts, np.random.default_rng(2))
    scan = sim.scanner_pdf([sim.scanner_image(front, np.random.default_rng(3))])
    r = ta.post("/courses/ttm4100-2027v/uploads", files=[("files", ("s.pdf", scan, "application/pdf"))],
                follow_redirects=False)
    uid = int(r.headers["location"].split("=")[1])
    assert app.state.yarats.uploads.wait(uid) == "done"
    st = ta.get(f"/api/sheet/{view.key.sheets[0].sheet_id}").json()
    assert st["section"] == "clean"
    assert [row["final"] for row in st["rows"]] == [expected[p] for p in sorted(expected)]

    # rebuilding is refused once there are answers; a late joiner gets a sheet of their own
    assert c.post("/rats/test-rat/build").status_code == 409
    old = {s.sheet_id for s in view.key.sheets}
    lines = GROUPS.read_text(encoding="utf-8").splitlines()
    _, token = roster(c, ("\n".join(lines) + '\n"Ny, Nils",505,nilsny@example.no,X,Team 3,9003\n').encode())
    c.post("/courses/ttm4100-2027v/students/apply", data={"token": token})
    assert "Build sheets for 1 student without one" in c.get("/rats/test-rat").text
    c.post("/rats/test-rat/build", data={"missing": "1"})
    late = store.builds("test-rat")[0]
    assert builds.wait(late["id"]) == "done", store.build(late["id"])["error"]
    view = app.state.yarats.rats.get("test-rat")
    assert len(view.key.sheets) == 5 and old < {s.sheet_id for s in view.key.sheets}
    assert [s.student.name for s in view.key.sheets if s.sheet_id not in old] == ["Nils Ny"]
    assert len(json.loads(json.dumps([dict(b) for b in store.builds("test-rat")]))) == 2
    assert "every student has a sheet" in c.post("/rats/test-rat/build", data={"missing": "1"}).text
    assert c.post("/rats/test-rat/build", data={"missing": "1"}).status_code == 409


def test_building_needs_students_and_an_admin(site, filled_rat):
    c = site["admin"]
    add_rat(site["app"], filled_rat)
    assert "add the roster" in c.get("/rats/test-rat").text
    r = c.post("/rats/test-rat/build")
    assert r.status_code == 409 and "no students" in r.text
    ta = TestClient(site["app"])
    sign_in(ta, "ta@example.com", course="ttm4100-2027v")
    assert ta.post("/rats/test-rat/build").status_code == 403
    assert "Build sheets" not in ta.get("/rats/test-rat").text
