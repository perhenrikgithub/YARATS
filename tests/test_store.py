"""The database: migrations, answer keys in and out, the per-RAT queries; statuses."""
import sqlite3

import pytest

pytest.importorskip("sqlalchemy")

from yarats.key import AnswerKey, KeyQuestion, KeySheet
from yarats.ratfile import Student
from yarats.web.db import DEV_HEAD, MIGRATIONS, SQUASHED, OldDatabase
from yarats.web.status import Status
from yarats.web.store import Store


def key(rat_id, *sheet_ids):
    return AnswerKey(rat_id, "v2", [
        KeySheet(sid, "Y1:" + sid, Student(f"s{i}", f"Student {i}", f"login{i}", str(i)), 2**64 - 1 - i,
                 [KeyQuestion(1, "q1", ["b", "a", "c", "d"]), KeyQuestion(2, "q2", ["a", "b", "c"])])
        for i, sid in enumerate(sheet_ids)])


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add_course("c1", "C1")
    for rat_id, sheets in (("rat1", ("AAAAAAAAA", "BBBBBBBBB")), ("rat2", ("CCCCCCCCC",))):
        s.save_rat(rat_id, "c1", rat_id.upper(), None, {"format": "yarats/rat-v1"})
        k = key(rat_id, *sheets)
        s.save_students("c1", (sh.student for sh in k.sheets))
        s.save_key(k)
    return s


def test_new_database_is_migrated(tmp_path):
    Store(tmp_path / "new.db")
    tables = {r[0] for r in sqlite3.connect(tmp_path / "new.db").execute("SELECT name FROM sqlite_master")}
    assert {"alembic_version", "users", "rats", "sheets", "scans", "answers", "pages"} <= tables
    Store(tmp_path / "new.db")                                # opening again changes nothing


def test_database_from_before_alembic_is_refused(tmp_path):
    db = tmp_path / "old.db"
    sqlite3.connect(db).executescript("CREATE TABLE scans (id INTEGER PRIMARY KEY);")
    with pytest.raises(OldDatabase, match="delete it"):
        Store(db)


def _stamped(db, version):
    """A database with the collapsed migration's schema (SQUASHED: what development's last
    revision had), stamped as a development revision."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    engine = create_engine(f"sqlite:///{db}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, SQUASHED)
    engine.dispose()
    con = sqlite3.connect(db)
    con.execute("UPDATE alembic_version SET version_num = ?", (version,))
    con.execute("INSERT INTO courses (id, code, semester, name, institution, programme, created, icon) "
                "VALUES ('c1', 'C1', '', '', '', '', 'now', 'book')")
    con.commit()
    con.close()


def test_a_database_at_the_last_development_revision_is_taken_over(tmp_path):
    db = tmp_path / "dev.db"
    _stamped(db, DEV_HEAD)                                    # 0012: the collapsed migration's schema
    assert Store(db).course("c1")["code"] == "C1"             # its data stays
    con = sqlite3.connect(db)
    version = con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    newest = max(p.name[:4] for p in (MIGRATIONS / "versions").glob("[0-9][0-9][0-9][0-9]_*.py"))
    assert version == newest > SQUASHED                       # taken over as 0013, then migrated on
    assert "results" in [c[1] for c in con.execute("PRAGMA table_info(rats)")]   # 0014 ran


def test_a_database_at_an_older_development_revision_is_refused(tmp_path):
    db = tmp_path / "older.db"
    _stamped(db, "0007")
    with pytest.raises(OldDatabase, match="revision 0007.*f53c064"):
        Store(db)


def test_answer_key_round_trip(store):
    k = store.answer_key("rat1")
    assert [s.sheet_id for s in k.sheets] == ["AAAAAAAAA", "BBBBBBBBB"]
    assert k.sheets[0].seed == 2**64 - 1                     # 64-bit seeds survive (stored as text)
    assert k.sheets[0].questions[0].options == ["b", "a", "c", "d"]
    assert k.sheets[1].student.name == "Student 1" and k.layout == "v2"
    assert [store.rat_of_sheet(s) for s in ("AAAAAAAAA", "BBBBBBBBB", "CCCCCCCCC", "ZZZZZZZZZ")] == [
        "rat1", "rat1", "rat2", None]


def test_bulk_queries_match_the_per_sheet_ones(store):
    store.save_scan("AAAAAAAAA", "AAAAAAAAA-00000001", 4,
                    [(1, ".F..", "B", ""), (2, "F?.", "review", "faint")])
    store.save_scan("AAAAAAAAA", "AAAAAAAAA-00000002", 4, [(1, "..F.", "C", ""), (2, "F..", "A", "")])
    store.save_scan("BBBBBBBBB", "BBBBBBBBB-00000003", 3, [(1, "....", "review", "empty")])
    store.save_scan("CCCCCCCCC", "CCCCCCCCC-00000004", 4, [(1, ".F..", "B", "")])
    answers, scans = store.all_answers("rat1"), store.latest_scans("rat1")
    assert set(answers) == set(scans) == {"AAAAAAAAA", "BBBBBBBBB"}          # rat2's sheet stays apart
    for sid in ("AAAAAAAAA", "BBBBBBBBB"):
        one = {p: dict(r) for p, r in store.answers(sid).items()}
        assert {p: dict(r) for p, r in answers[sid].items()} == one
        assert dict(scans[sid]) == dict(store.latest_scan(sid))
    assert scans["AAAAAAAAA"]["image"] == "AAAAAAAAA-00000002"
    assert store.rat_has_answers("rat2") and [c["new"] for c in store.changes("CCCCCCCCC")] == ["B"]


def test_status():
    assert Status.of(False, [], False) is Status.NOT_SCANNED
    assert Status.of(True, [3], False) is Status.NEEDS_TA
    assert Status.of(True, [], False) is Status.TO_ACCEPT
    assert Status.of(True, [], True) is Status.DONE


def test_a_roster_doesnt_rename_students_of_another_course(tmp_path):
    from yarats.ratfile import Student
    from yarats.web.store import Store
    store = Store(tmp_path / "y.db")
    for cid in ("a", "b"):
        store.add_course(cid, cid.upper())
    store.save_students("a", [Student("s1", "Kari Nordmann", "kari", "1"), Student("s2", "Ola", "ola", "1")])
    store.save_students("b", [Student("s1", "Someone Else", "other", "7")])
    a, b = store.enrollments("a")["s1"], store.enrollments("b")["s1"]
    assert (a["name"], a["login"], a["team"]) == ("Kari Nordmann", "kari", "1")
    assert (b["name"], b["team"]) == ("Kari Nordmann", "7")                    # the team is the course's own
    store.save_students("a", [Student("s1", "Renamed", "kari", "2"), Student("s2", "Ola Ås", "ola", "1")])
    now = store.enrollments("a")
    assert (now["s1"]["name"], now["s1"]["team"]) == ("Kari Nordmann", "2")
    assert now["s2"]["name"] == "Ola Ås"                                        # only on this course: updated
    assert [r["field"] for r in store.audit("enrollment", "a/s1")] == ["team", None]
