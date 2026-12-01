"""What the tRAT builds on (docs/trat-plan.md, part 1): a RAT is never read stale, and the review queue."""
import json

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.build_sheets import plan_sheet
from yarats.key import AnswerKey
from yarats.layout import load_layout
from yarats.ratfile import Student, load_rat
from yarats.web.app import create_app
from yarats.web.sheets import Sheets

from .conftest import EXAMPLES, sign_in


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


# ---- a RAT is read fresh ---------------------------------------------------------------
def test_a_rat_changed_behind_the_sites_back_is_seen_at_once(site):
    c, rid = site["c"], site["rat"]
    c.rats.get(rid)                                                         # read once
    data = json.loads(c.store.rat(rid)["data"])
    data["rat"]["title"] = "RAT 3 · Changed"
    c.store.save_rat_data(rid, data, "RAT 3 · Changed", None, None)
    assert c.rats.get(rid).rat.title == "RAT 3 · Changed"
    assert c.rats.of_sheet(site["sheets"]["s3"]).id == rid and c.rats.of_sheet("ZZZZZZZZZ") is None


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
