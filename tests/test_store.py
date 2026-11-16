"""The scan database: migrations and the per-sheet queries; sheet statuses."""
import sqlite3

import pytest

pytest.importorskip("fastapi")

from yarats.web.status import Status
from yarats.web.store import MIGRATIONS, Store

OLD_SCHEMA = """
CREATE TABLE scans (id INTEGER PRIMARY KEY AUTOINCREMENT, sheet_id TEXT NOT NULL, created TEXT NOT NULL,
    image TEXT, markers INTEGER, review_bubble INTEGER NOT NULL DEFAULT 0,
    confirmed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE answers (sheet_id TEXT NOT NULL, position INTEGER NOT NULL, states TEXT, auto TEXT,
    final TEXT, source TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY (sheet_id, position));
CREATE TABLE changes (id INTEGER PRIMARY KEY AUTOINCREMENT, sheet_id TEXT NOT NULL, position INTEGER,
    old TEXT, new TEXT, source TEXT NOT NULL, at TEXT NOT NULL);
INSERT INTO answers VALUES ('AAAAAAAAA', 1, '.F..', 'B', 'B', 'scan', 'then');
"""


def version(path) -> int:
    return sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0]


def test_new_database_is_current(tmp_path):
    Store(tmp_path / "new.db")
    assert version(tmp_path / "new.db") == len(MIGRATIONS)


def test_old_database_is_migrated_and_keeps_its_data(tmp_path):
    db = tmp_path / "old.db"
    sqlite3.connect(db).executescript(OLD_SCHEMA)          # before answers.reason, no user_version
    store = Store(db)
    assert version(db) == len(MIGRATIONS)
    columns = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(scans)")}
    assert "review_bubble" not in columns and "confirmed" in columns
    assert store.answers("AAAAAAAAA")[1]["final"] == "B" and store.answers("AAAAAAAAA")[1]["reason"] is None
    Store(db)                                              # opening again changes nothing
    assert version(db) == len(MIGRATIONS)


def test_bulk_queries_match_the_per_sheet_ones(tmp_path):
    store = Store(tmp_path / "s.db")
    store.save_scan("AAAAAAAAA", "AAAAAAAAA-00000001", 4,
                    [(1, ".F..", "B", ""), (2, "F?..", "review", "faint")])
    store.save_scan("AAAAAAAAA", "AAAAAAAAA-00000002", 4, [(1, "..F.", "C", ""), (2, "F...", "A", "")])
    store.save_scan("BBBBBBBBB", "BBBBBBBBB-00000003", 3, [(1, "....", "review", "empty")])
    answers, scans = store.all_answers(), store.latest_scans()
    for sid in ("AAAAAAAAA", "BBBBBBBBB"):
        one = {p: dict(r) for p, r in store.answers(sid).items()}
        assert {p: dict(r) for p, r in answers[sid].items()} == one
        assert dict(scans[sid]) == dict(store.latest_scan(sid))
    assert scans["AAAAAAAAA"]["image"] == "AAAAAAAAA-00000002"


def test_status():
    assert Status.of(False, [], False) is Status.NOT_SCANNED
    assert Status.of(True, [3], False) is Status.NEEDS_TA
    assert Status.of(True, [], False) is Status.TO_CONFIRM
    assert Status.of(True, [], True) is Status.DONE
    assert [s.value for s in sorted(Status, key=lambda s: s.order)] == \
        ["needs_ta", "to_confirm", "not_scanned", "done"]
    assert {s.label for s in Status} == {"Needs TA", "Ready to confirm", "Not scanned", "Done"}
