"""SQLite storage for the scanning website.

Tables
    scans    one row per accepted photo or scanned page (newest per sheet is the
             current one). `image` names its image files. A phone photo's are
             deleted when a TA confirms the sheet; a scanned page's stay until the
             RAT is closed. `page_id` is set for a scanned page, `blank` for a sheet
             with no mark anywhere. `confirmed`: a TA confirmed (phone) or accepted
             (PDF) it; a clean or blank page is confirmed as it is read.
    answers  current answer per sheet and printed position:
             auto   what the reader decided ("A".."E" or "review"; scans made before
                    empty rows went to review may still say "blank")
             final  what counts ("A".."E", "blank"; NULL while waiting for a TA.
                    Only a TA or manual entry sets "blank")
             reason why the reader sent the row to review (see yarats.scan.rules.REASONS)
             source "scan", "ta" or "manual"
    changes  every change to an answer, with who/when (spec FR16)
    uploads  one per uploaded PDF: file name, pages, how many are read, state
    pages    one per page of an upload: its outcome (yarats.scan.pdf), sheet id,
             page image, and for a page nobody could identify, the sheet a TA
             assigned it to
    no_sheet a student without a scanned sheet whom a TA marked 0 ("zero") or gave
             a score by hand ("score", `points`). A scan arriving later replaces it.

The schema version is SQLite's user_version; MIGRATIONS bring an older database
up to date when the store opens it.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id TEXT NOT NULL,
    created TEXT NOT NULL,
    image TEXT,
    markers INTEGER,
    confirmed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS answers (
    sheet_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    states TEXT,
    auto TEXT,
    final TEXT,
    source TEXT NOT NULL,
    updated TEXT NOT NULL,
    reason TEXT,
    PRIMARY KEY (sheet_id, position)
);
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id TEXT NOT NULL,
    position INTEGER,
    old TEXT,
    new TEXT,
    source TEXT NOT NULL,
    at TEXT NOT NULL
);
"""


def _v1_tables(db: sqlite3.Connection) -> None:
    db.executescript(SCHEMA_V1)


def _v2_answer_reason(db: sqlite3.Connection) -> None:
    """Databases made before answers.reason existed (SCHEMA_V1 now has it)."""
    if "reason" not in {r[1] for r in db.execute("PRAGMA table_info(answers)")}:
        db.execute("ALTER TABLE answers ADD COLUMN reason TEXT")


def _v3_drop_unused_scan_column(db: sqlite3.Connection) -> None:
    """scans.review_bubble came from sheet layout v1 and was never used after it."""
    if "review_bubble" in {r[1] for r in db.execute("PRAGMA table_info(scans)")}:
        db.execute("ALTER TABLE scans DROP COLUMN review_bubble")


def _v4_pdf_uploads(db: sqlite3.Connection) -> None:
    """Scanned PDFs: uploads, their pages, scans from a page, sheets without a scan."""
    db.executescript("""
    ALTER TABLE scans ADD COLUMN page_id INTEGER;
    ALTER TABLE scans ADD COLUMN blank INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE uploads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT NOT NULL,
        created TEXT NOT NULL,
        pages INTEGER NOT NULL DEFAULT 0,
        done INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL,                 -- reading, done, failed
        error TEXT
    );
    CREATE TABLE pages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        upload_id INTEGER NOT NULL REFERENCES uploads(id),
        page INTEGER NOT NULL,
        outcome TEXT NOT NULL,               -- sheet, no_sheet, unreadable, unknown, duplicate
        sheet_id TEXT,
        markers INTEGER,
        message TEXT,
        image TEXT,
        assigned TEXT,                       -- unreadable page: the sheet a TA said it is
        UNIQUE (upload_id, page)
    );
    CREATE TABLE no_sheet (
        sheet_id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,                  -- zero, score
        points INTEGER NOT NULL,
        at TEXT NOT NULL
    );
    """)


MIGRATIONS = [_v1_tables, _v2_answer_reason, _v3_drop_unused_scan_column, _v4_pdf_uploads]
# user_version n -> n + 1 runs MIGRATIONS[n]


def migrate(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    for n in range(version, len(MIGRATIONS)):
        with db:
            MIGRATIONS[n](db)
            db.execute(f"PRAGMA user_version = {n + 1}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()          # several TAs may scan at once
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        migrate(self._db)

    # ---- reads -------------------------------------------------------------
    def answers(self, sheet_id: str) -> dict[int, sqlite3.Row]:
        rows = self._db.execute("SELECT * FROM answers WHERE sheet_id=?", (sheet_id,)).fetchall()
        return {r["position"]: r for r in rows}

    def all_answers(self) -> dict[str, dict[int, sqlite3.Row]]:
        """Every sheet's answers in one query: sheet id -> position -> row."""
        out: dict[str, dict[int, sqlite3.Row]] = {}
        for r in self._db.execute("SELECT * FROM answers"):
            out.setdefault(r["sheet_id"], {})[r["position"]] = r
        return out

    def latest_scans(self) -> dict[str, sqlite3.Row]:
        """Every sheet's newest scan in one query."""
        rows = self._db.execute(
            "SELECT * FROM scans WHERE id IN (SELECT MAX(id) FROM scans GROUP BY sheet_id)")
        return {r["sheet_id"]: r for r in rows}

    def latest_scan(self, sheet_id: str) -> sqlite3.Row | None:
        return self._db.execute("SELECT * FROM scans WHERE sheet_id=? ORDER BY id DESC LIMIT 1",
                                (sheet_id,)).fetchone()

    def has_answers(self, sheet_id: str) -> bool:
        return self._db.execute("SELECT 1 FROM answers WHERE sheet_id=? LIMIT 1",
                                (sheet_id,)).fetchone() is not None

    def changes(self, sheet_id: str) -> list[sqlite3.Row]:
        return self._db.execute("SELECT * FROM changes WHERE sheet_id=? ORDER BY id DESC",
                                (sheet_id,)).fetchall()

    # ---- writes ------------------------------------------------------------
    def save_scan(self, sheet_id: str, image: str, markers: int,
                  rows: list[tuple[int, str, str, str]], *, page_id: int | None = None,
                  blank: bool = False, confirmed: bool = False,
                  finals: dict[int, str | None] | None = None) -> int:
        """Store a scan and replace the sheet's answers with what it read.
        rows: (position, states, auto, reason) where auto is a letter, "review" or
        "blank". A row's final answer is its auto letter (none for "review"), unless
        `finals` gives it. A sheet marked without a scan (no_sheet) loses that mark."""
        now = _now()
        finals = finals or {}
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO scans (sheet_id, created, image, markers, page_id, blank, confirmed) "
                "VALUES (?,?,?,?,?,?,?)",
                (sheet_id, now, image, markers, page_id, int(blank), int(confirmed)))
            old = self.answers(sheet_id)
            for pos, states, auto, reason in rows:
                final = finals[pos] if pos in finals else (None if auto == "review" else auto)
                self._db.execute(
                    "INSERT OR REPLACE INTO answers (sheet_id, position, states, auto, final, source, "
                    "updated, reason) VALUES (?,?,?,?,?,?,?,?)",
                    (sheet_id, pos, states, auto, final,
                     old[pos]["source"] if pos in finals and pos in old else "scan", now, reason or None))
                prev = old[pos]["final"] if pos in old else None
                if pos not in old or prev != final:
                    self._db.execute(
                        "INSERT INTO changes (sheet_id, position, old, new, source, at) VALUES (?,?,?,?,?,?)",
                        (sheet_id, pos, prev, final, "scan", now))
            self._clear_no_sheet(sheet_id, now)
            return cur.lastrowid

    def set_answer(self, sheet_id: str, position: int, value: str, source: str) -> None:
        now = _now()
        with self._lock, self._db:
            row = self._db.execute("SELECT * FROM answers WHERE sheet_id=? AND position=?",
                                   (sheet_id, position)).fetchone()
            old = row["final"] if row else None
            if row:
                self._db.execute("UPDATE answers SET final=?, source=?, updated=? "
                                 "WHERE sheet_id=? AND position=?", (value, source, now, sheet_id, position))
            else:
                self._db.execute("INSERT INTO answers (sheet_id, position, states, auto, final, "
                                 "source, updated) VALUES (?,?,?,?,?,?,?)",
                                 (sheet_id, position, None, None, value, source, now))
            self._db.execute(
                "INSERT INTO changes (sheet_id, position, old, new, source, at) VALUES (?,?,?,?,?,?)",
                (sheet_id, position, old, value, source, now))

    def confirmed_sheets(self) -> list[str]:
        """Sheets whose current scan is a confirmed phone photo but still has images
        on record. (Scanned pages keep their images until the RAT is closed.)"""
        rows = self._db.execute(
            "SELECT s.sheet_id FROM scans s WHERE s.confirmed=1 AND s.page_id IS NULL AND s.id = "
            "(SELECT MAX(id) FROM scans WHERE sheet_id=s.sheet_id) "
            "AND EXISTS (SELECT 1 FROM scans WHERE sheet_id=s.sheet_id AND image IS NOT NULL)").fetchall()
        return [r["sheet_id"] for r in rows]

    def forget_images(self, sheet_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE scans SET image=NULL WHERE sheet_id=?", (sheet_id,))

    def discard_scan(self, sheet_id: str) -> None:
        """Retake: forget the sheet's scans and answers, so it counts as not scanned
        and the next photo goes in as a first scan. The change log keeps a note."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM answers WHERE sheet_id=?", (sheet_id,))
            self._db.execute("DELETE FROM scans WHERE sheet_id=?", (sheet_id,))
            self._db.execute(
                "INSERT INTO changes (sheet_id, position, old, new, source, at) VALUES (?,?,?,?,?,?)",
                (sheet_id, None, None, "scan discarded (retake)", "ta", _now()))

    def confirm(self, sheet_id: str) -> None:
        with self._lock, self._db:
            scan = self.latest_scan(sheet_id)
            if scan:
                self._db.execute("UPDATE scans SET confirmed=1 WHERE id=?", (scan["id"],))
                self._db.execute(
                    "INSERT INTO changes (sheet_id, position, old, new, source, at) VALUES (?,?,?,?,?,?)",
                    (sheet_id, None, None, "confirmed", "ta", _now()))

    # ---- sheets without a scan ---------------------------------------------
    def no_sheet(self) -> dict[str, sqlite3.Row]:
        return {r["sheet_id"]: r for r in self._db.execute("SELECT * FROM no_sheet")}

    def set_no_sheet(self, sheet_id: str, kind: str, points: int) -> None:
        """Mark as 0 (kind "zero") or Sheet missing with a score by hand ("score")."""
        now = _now()
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO no_sheet (sheet_id, kind, points, at) VALUES (?,?,?,?)",
                             (sheet_id, kind, points, now))
            self._note(sheet_id, "marked 0 (no sheet)" if kind == "zero"
                       else f"sheet missing: score {points} entered by hand", now)

    def clear_no_sheet(self, sheet_id: str) -> None:
        with self._lock, self._db:
            self._clear_no_sheet(sheet_id, _now(), "undone")

    def _clear_no_sheet(self, sheet_id: str, now: str, why: str = "replaced by a scan") -> None:
        if self._db.execute("DELETE FROM no_sheet WHERE sheet_id=?", (sheet_id,)).rowcount:
            self._note(sheet_id, f"no-sheet mark {why}", now)

    def _note(self, sheet_id: str, text: str, now: str) -> None:
        """A change-log line about the whole sheet (no question), by a TA."""
        self._db.execute("INSERT INTO changes (sheet_id, position, old, new, source, at) "
                         "VALUES (?,?,?,?,?,?)", (sheet_id, None, None, text, "ta", now))

    # ---- uploads and pages -------------------------------------------------
    def new_upload(self, filename: str, pages: int) -> int:
        with self._lock, self._db:
            return self._db.execute("INSERT INTO uploads (filename, created, pages, state) VALUES (?,?,?,?)",
                                    (filename, _now(), pages, "reading")).lastrowid

    def upload(self, upload_id: int) -> sqlite3.Row | None:
        return self._db.execute("SELECT * FROM uploads WHERE id=?", (upload_id,)).fetchone()

    def uploads(self) -> list[sqlite3.Row]:
        return self._db.execute("SELECT * FROM uploads ORDER BY id DESC").fetchall()

    def upload_progress(self, upload_id: int, done: int, state: str = "reading",
                        error: str | None = None) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE uploads SET done=?, state=?, error=? WHERE id=?",
                             (done, state, error, upload_id))

    def add_page(self, upload_id: int, page: int, outcome: str, sheet_id: str | None = None,
                 markers: int | None = None, message: str = "", image: str | None = None) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT OR REPLACE INTO pages (upload_id, page, outcome, sheet_id, markers, message, image) "
                "VALUES (?,?,?,?,?,?,?)",
                (upload_id, page, outcome, sheet_id, markers, message, image)).lastrowid

    def page(self, page_id: int) -> sqlite3.Row | None:
        return self._db.execute("SELECT * FROM pages WHERE id=?", (page_id,)).fetchone()

    def pages(self, outcome: str | None = None) -> list[sqlite3.Row]:
        if outcome:
            return self._db.execute("SELECT * FROM pages WHERE outcome=? ORDER BY upload_id, page",
                                    (outcome,)).fetchall()
        return self._db.execute("SELECT * FROM pages ORDER BY upload_id, page").fetchall()

    def assigned_pages(self) -> dict[str, sqlite3.Row]:
        """Sheet id -> the newest unreadable page a TA said is that sheet's (shown
        beside the sheet for entering it by hand when it couldn't be read again)."""
        rows = self._db.execute("SELECT * FROM pages WHERE assigned IS NOT NULL ORDER BY id")
        return {r["assigned"]: r for r in rows}

    def set_page(self, page_id: int, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._db:
            self._db.execute(f"UPDATE pages SET {cols} WHERE id=?", (*fields.values(), page_id))
