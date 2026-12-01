"""What the tRAT builds on (docs/trat-plan.md, part 1): a sheet keeps its printed team,
Absent is its own mark, every change is logged, a RAT is never read stale, refused
requests are pages for the browser, and the review queue."""
import json
import sqlite3

import pytest

pytest.importorskip("fastapi")

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from yarats.build_sheets import plan_sheet
from yarats.key import AnswerKey
from yarats.layout import load_layout
from yarats.ratfile import Student, load_rat
from yarats.web.app import create_app
from yarats.web.db import MIGRATIONS
from yarats.web.results import course_scores
from yarats.web.sheets import Sheets
from yarats.web.store import Store

from .conftest import EXAMPLES, sign_in

HTML = {"Accept": "text/html,application/xhtml+xml"}


@pytest.fixture
def site(tmp_path):
    """The example RAT with sheets for three students in teams 1, 1 and 2 (no LaTeX
    needed: the answer key is planned, not built), an admin signed in."""
    app = create_app(tmp_path / "data")
    c = app.state.yarats
    rat = load_rat(EXAMPLES / "test_example.json")
    course = c.rats.course_of_file(rat)
    c.rats.import_rat(rat, json.loads((EXAMPLES / "test_example.json").read_text()), course)
    students = [Student("s1", "Kari Nordmann", "kari", "1"), Student("s2", "Ola Ås", "ola", "1"),
                Student("s3", "Per Berg", "per", "2")]
    c.store.save_students(course, students)
    c.rats.import_key(AnswerKey(rat.id, load_layout().version, [plan_sheet(rat, s) for s in students]))
    client = TestClient(app)
    uid = sign_in(client, "boss@example.com", course=course, role="admin")
    sheets = {s.student.id: s.sheet_id for s in c.store.answer_key(rat.id).sheets}
    return {"client": client, "c": c, "rat": rat.id, "course": course, "sheets": sheets, "uid": uid}


# ---- a sheet keeps the team printed on it --------------------------------------------
def test_a_new_roster_does_not_move_printed_sheets(site):
    c, course = site["c"], site["course"]
    c.store.save_students(course, [Student("s1", "Kari Nordmann", "kari", "2"),     # Kari moves to team 2
                                   Student("s2", "Ola Ås", "ola", "1"),
                                   Student("s3", "Per Berg", "per", "2")])
    teams = {s.student.id: s.student.team for s in c.store.answer_key(site["rat"]).sheets}
    assert teams == {"s1": "1", "s2": "1", "s3": "2"}                       # as printed
    assert c.rats.get(site["rat"]).sheets.state(site["sheets"]["s1"])["student"]["team"] == "1"
    table = {s["id"]: s["team"] for s in course_scores(c, course)["students"]}
    assert table == {"s1": "2", "s2": "1", "s3": "2"}                       # the course table: today's teams


def test_old_sheets_get_their_team_from_the_roster_when_migrated(tmp_path):
    db = tmp_path / "old.db"
    Store(db)                                                               # at the newest revision
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0006")                                     # sheets without a team
    con = sqlite3.connect(db)
    con.executescript("""
        INSERT INTO courses (id, code, semester, name, institution, programme, created, icon)
            VALUES ('c1', 'C1', '', '', '', '', 'now', 'book');
        INSERT INTO students (id, name, login, updated) VALUES ('s1', 'Kari', '', 'now');
        INSERT INTO enrollments (course_id, student_id, team, section, active, updated)
            VALUES ('c1', 's1', '7', '', 1, 'now');
        INSERT INTO rats (id, course_id, title, data, state, created, revision)
            VALUES ('r1', 'c1', 'RAT 1', '{}', 'printed', 'now', 0);
        INSERT INTO sheets (sheet_id, rat_id, student_id, qr, seed, layout, questions)
            VALUES ('AAAAAAAAA', 'r1', 's1', 'q', '1', 'v2', '[]');
    """)
    con.commit()
    con.close()
    Store(db)                                                               # migrates up again
    assert sqlite3.connect(db).execute("SELECT team FROM sheets").fetchone() == ("7",)


# ---- Absent --------------------------------------------------------------------------
def test_absent_is_its_own_mark(site):
    client, c, sid = site["client"], site["c"], site["sheets"]["s1"]
    r = client.post(f"/sheet/{sid}/no-sheet", data={"kind": "absent"}, follow_redirects=False)
    assert r.status_code == 303
    st = c.rats.get(site["rat"]).sheets.state(sid)
    assert (st["status"], st["points"], st["section"]) == ("done", 0, "no_sheet")
    assert st["status_label"] == "Absent"
    assert st["no_sheet"] == {"kind": "absent", "points": 0}
    assert c.store.changes(sid)[0]["new"] == "marked absent (0)"
    assert "Absent" in client.get(f"/rats/{site['rat']}").text
    client.post(f"/sheet/{sid}/no-sheet", data={"kind": "zero"})            # there after all, no sheet
    assert c.rats.get(site["rat"]).sheets.state(sid)["no_sheet"] == {"kind": "zero", "points": 0}
    assert client.post(f"/sheet/{sid}/no-sheet", data={"kind": "late"}).status_code == 422


# ---- the audit log ----------------------------------------------------------------------
def test_roster_staff_and_course_changes_are_logged(site):
    c, course, me = site["c"], site["course"], site["uid"]
    c.store.save_students(course, [Student("s1", "Kari Nordmann", "kari", "3"),
                                   Student("s4", "Ny Student", "ny", "2")], deactivate_others=True, user=me)
    log = {(r["key"].split("/")[1], r["field"], r["old"], r["new"]) for r in c.store.audit("enrollment")}
    assert {("s1", "team", "1", "3"), ("s2", "active", "True", "False"), ("s3", "active", "True", "False"),
            ("s4", None, None, "joined: Ny Student, team 2")} <= log
    mine = [r for r in c.store.audit("enrollment") if r["field"] or "Ny Student" in r["new"]]
    assert mine and all(r["user_id"] == me for r in mine)              # not the fixture's import

    ta = c.store.add_user("ta@example.com", "Tor Ta", by=me)
    c.store.set_role(course, ta, "ta", by=me)
    c.store.set_role(course, ta, None, by=me)
    roles = [(r["old"], r["new"]) for r in c.store.audit("staff", f"{course}/{ta}")]
    assert roles == [("ta", None), (None, "ta")]                             # newest first
    c.store.use_invites(ta, "argon2-hash-not-logged")
    pw = c.store.audit("user", str(ta))[0]
    assert (pw["field"], pw["old"], pw["new"], pw["user_id"]) == ("password_hash", None, "(changed)", ta)
    assert not any("argon2" in (r["new"] or "") for r in c.store.audit())

    c.courses.schedule(course, "archive", me)
    c.courses.keep(course, me)
    fields = [(r["field"], r["new"]) for r in c.store.audit("course", course)]
    assert ("end_action", "archive") in fields and ("end_action", None) in fields


def test_routes_log_who_did_it(site):
    client, c, course, me = site["client"], site["c"], site["course"], site["uid"]
    client.post(f"/courses/{course}/staff",
                data={"email": "new@example.com", "name": "ny person", "role": "ta"})
    added = c.store.user_by_email("new@example.com")["id"]
    assert c.store.audit("staff", f"{course}/{added}")[0]["user_id"] == me
    assert c.store.audit("user", str(added))[0]["name"] == c.store.user(me)["name"]


# ---- a RAT is read fresh ---------------------------------------------------------------
def test_a_rat_changed_behind_the_sites_back_is_seen_at_once(site):
    c, rid = site["c"], site["rat"]
    c.rats.get(rid)                                                         # read once
    data = json.loads(c.store.rat(rid)["data"])
    data["rat"]["title"] = "RAT 3 · Changed"
    c.store.save_rat_data(rid, data, "RAT 3 · Changed", None, None)
    assert c.rats.get(rid).rat.title == "RAT 3 · Changed"
    assert c.rats.of_sheet(site["sheets"]["s3"]).id == rid and c.rats.of_sheet("ZZZZZZZZZ") is None


# ---- refused requests -------------------------------------------------------------------
def test_refused_form_posts_are_pages_and_the_api_stays_json(site):
    client, sid = site["client"], site["sheets"]["s1"]
    r = client.post(f"/sheet/{sid}/no-sheet", data={"kind": "score", "points": "99"}, headers=HTML)
    assert r.status_code == 422 and r.headers["content-type"].startswith("text/html")
    assert "Check what you entered" in r.text and "whole number from 0 to" in r.text
    client.post(f"/rats/{site['rat']}/close")
    r = client.post(f"/rats/{site['rat']}/close", headers=HTML)              # closed already
    assert r.status_code == 409 and "printed sheets can be closed" in r.text
    r = client.get("/rats/nope/edit", headers=HTML)
    assert r.status_code == 404 and "on a course you work on" in r.text
    r = client.post(f"/sheet/{sid}/no-sheet", data={}, headers=HTML)
    assert r.status_code == 422 and "(kind)" in r.text
    assert client.post(f"/sheet/{sid}/no-sheet", data={"kind": "score", "points": "99"}).json()["detail"]
    r = client.get("/api/sheet/nope", headers=HTML)                         # the API answers JSON to anyone
    assert r.status_code == 404 and r.json() == {"detail": "Not found"}


# ---- the review queue ------------------------------------------------------------------
def test_next_flagged_sheet():
    def st(sid, name, status="needs_ta"):
        return {"sheet_id": sid, "student": {"name": name}, "section": "flagged", "status": status}
    states = [st("A", "Ann Aas"), st("B", "Bo Berg", "done"), st("C", "Cy Cruz"), st("D", "Di Dahl")]
    assert Sheets.next_flagged(states) == "A"
    assert Sheets.next_flagged(states, after="A") == "C"                    # B is done
    assert Sheets.next_flagged(states, after="D") == "A"                    # round again
    assert Sheets.next_flagged(states, after="A", held={"C"}) == "D"        # C is open elsewhere
    assert Sheets.next_flagged(states, held={"A", "C", "D"}) == "A"         # all open elsewhere: the first
    assert Sheets.next_flagged([st("B", "Bo Berg", "done")]) is None
