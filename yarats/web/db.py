"""The database: SQLAlchemy models (the schema), the engine, and migrations.

SQLite in WAL mode, one file (data/yarats.db). Alembic migrations live in
yarats/web/migrations and run when the site starts. The models are the one
description of the schema; store.py queries them with SQLAlchemy Core and gets
rows that read like dicts (row["field"]).

Tables
    courses       one per course offering (TTM4100 in 2027V): id is its slug,
                  "ttm4100-2027v", used in addresses; `icon` shown on its card;
                  `end_action` and `end_at` when it is to be archived or deleted,
                  `archived_at` once archived (courses.py)
    users         staff accounts: email, name, password hash; `site_admin` may
                  create courses
    course_staff  who works on which course, as "admin" (course responsible: adds
                  staff and RATs) or "ta" (uploads and reviews)
    invites       one-time links for setting a password (a new account, or a reset)
    students      people on a roster: id (Canvas user id, or the roster's id), name,
                  login
    enrollments   a student in a course: team, section; `active` is false for a
                  student who left
    rats          one per RAT, in a course: the RAT file (JSON, yarats/rat-v1) and its state
                  (draft: no sheets yet; printed: sheets built; closed: scores final,
                  scan images deleted); `has_trat`: the RAT has a tRAT (decided while a
                  draft); `trat_state`: the tRAT not started (NULL), "open" (teams can
                  scratch), "closed" or "cancelled" (the iRAT counts for it); `in_scores`
                  false: left out of the scores' download by hand; `trat_minutes`: the
                  tRAT's time limit, counted from `trat_opened_at`, and
                  `trat_autoclose`: it closes by itself then; `trat_close_when_done`:
                  it closes by itself once every team has found every answer;
                  `trat_message`: a line the staff sent to the teams' phones, since
                  `trat_message_at` (NULL: none); `results`: once the
                  course is archived, how many chose each option of each iRAT question
                  (web/stats.py snapshot), kept when the sheets and answers go; `delete_at`:
                  an admin asked for the RAT (built sheets) to be deleted, which happens
                  then, a day after asking, unless kept (courses.py)
    builds        each time a RAT's sheets were built: layout, PDF file (the students'
                  sheets, then the team sheets), state
    downloads     who downloaded a build's PDF, and when (a RAT counts as printed once
                  its PDF is downloaded)
    sheets        the answer key: per printed sheet, its RAT, student, seed and the
                  question and option order (JSON, as in key.KeySheet), and the team
                  printed on it: the student's team for that RAT, whatever later
                  rosters say
    scans         one row per scanned page that held a sheet (newest per sheet is the
                  current one). `image` names its image files, kept until the RAT is
                  closed. `blank`: no mark anywhere on the sheet. `confirmed`: finished
                  (a clean or blank sheet as it is read, a flagged one when a TA accepts it).
    answers       current answer per sheet and printed position:
                  auto   what the reader decided ("A".."E", "review" or "blank")
                  final  what counts ("A".."E", "blank"; NULL while waiting for a TA)
                  reason why the reader sent the row to review (scan.rules.REASONS)
                  source "scan", "ta" or "manual"
    changes       every change to an answer or a sheet, with who and when (FR16)
    rat_changes   every change to a RAT after its sheets were built: text fixes and
                  scoring adjustments, with who, when and (scoring) why
    audit         every other change (FR16): courses, accounts, staff roles, the
                  roster, RATs deleted or closed. `what` and `key` name the thing
                  ("course" "ttm4100-2027v", "staff" "ttm4100-2027v/3", "enrollment"
                  "ttm4100-2027v/<student id>"), `field` what changed, old and new
    uploads       one per uploaded PDF, in a course: file name, pages, how many are
                  read, state
    pages         one per page of an upload: its outcome (yarats.scan.pdf), sheet id,
                  RAT, page image, and for an unreadable page the sheet a TA assigned
    no_sheet      a student without a scanned sheet whom a TA gave 0 ("absent"; "zero"
                  from before is the same) or a score by hand ("score"). A scan arriving later
                  replaces it.
    team_sheets   the tRAT: one per team and RAT, with the team's option order (as
                  `sheets.questions`), and the hashes of its link token and short code
    scratches     every scratch on a team's card: question (its number on the team
                  sheet), attempt (1, 2, ...: unique per question, so two phones can't
                  both make the first), letter, when, which phone (`device`); a TA
                  may void one (`void_at`, why)
    trat_scores   a student's tRAT score set by hand, with why: it replaces the
                  team's score for that student
    review_holds  a flagged sheet a TA has open in the review screen, until when
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# The migrations written during development (0001-0012) were collapsed into one, 0013,
# before the site went into use (2026-12-06). A database at 0012 has 0013's schema and
# is taken over as it is; one at an older development revision is refused (OldDatabase).
# Revision ids keep counting from here, so they never repeat one of those.
DEV_HEAD, SQUASHED = "0012", "0013"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk": "pk_%(table_name)s"})


class Course(Base):
    __tablename__ = "courses"
    id = Column(String, primary_key=True)                 # slug: ttm4100-2027v
    code = Column(String, nullable=False)
    semester = Column(String, nullable=False, default="")
    name = Column(String, nullable=False, default="")
    institution = Column(String, nullable=False, default="")
    programme = Column(String, nullable=False, default="")    # no longer asked for; kept for old courses
    created = Column(String, nullable=False, default=now)
    icon = Column(String, nullable=False, default="book", server_default="book")   # a Font Awesome name
    end_action = Column(String)                           # asked for: "archive" or "delete", at end_at
    end_at = Column(String)
    archived_at = Column(String)                          # archived: its RATs kept, read-only
    trat_weight = Column(Integer, nullable=False, default=30, server_default="30")   # % of a RAT's total
    best_rats = Column(Integer)                           # a student's total: their best n RATs (None: all)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String, nullable=False, unique=True)
    name = Column(String, nullable=False)
    password_hash = Column(String)                        # none until set through an invite link
    site_admin = Column(Boolean, nullable=False, default=False, server_default="0")
    active = Column(Boolean, nullable=False, default=True)
    created = Column(String, nullable=False, default=now)
    session_gen = Column(Integer, nullable=False, default=0, server_default="0")   # +1: every session ends


class CourseStaff(Base):
    __tablename__ = "course_staff"
    course_id = Column(String, ForeignKey("courses.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    role = Column(String, nullable=False)                 # admin, ta


class Invite(Base):
    __tablename__ = "invites"
    token_hash = Column(String, primary_key=True)         # sha256 of the token in the link
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires = Column(String, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))


class Student(Base):
    __tablename__ = "students"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    login = Column(String, nullable=False, default="")    # username / student number; never printed
    updated = Column(String, nullable=False, default=now)


class Enrollment(Base):
    __tablename__ = "enrollments"
    course_id = Column(String, ForeignKey("courses.id"), primary_key=True)
    student_id = Column(String, ForeignKey("students.id"), primary_key=True)
    team = Column(String)
    section = Column(String, nullable=False, default="")
    active = Column(Boolean, nullable=False, default=True)
    updated = Column(String, nullable=False, default=now)


class Rat(Base):
    __tablename__ = "rats"
    id = Column(String, primary_key=True)
    course_id = Column(String, ForeignKey("courses.id"), index=True)
    title = Column(String, nullable=False)
    date = Column(String)
    data = Column(Text, nullable=False)                   # the RAT file (JSON)
    state = Column(String, nullable=False, default="draft")   # draft, printed, closed
    has_trat = Column(Boolean, nullable=False, default=True, server_default="1")
    in_scores = Column(Boolean, nullable=False, default=True, server_default="1")   # False: left out by hand
    trat_state = Column(String)                           # NULL (not started), open, closed, cancelled
    trat_opened_at = Column(String)                       # the tRAT was last opened at
    trat_minutes = Column(Integer)                        # its time limit (None: none)
    trat_autoclose = Column(Boolean, nullable=False, default=False, server_default="0")   # closes at the time
    trat_close_when_done = Column(Boolean, nullable=False, default=False,
                                  server_default="0")    # closes when every team is done
    trat_message = Column(String)                         # a line shown on the teams' phones (None: none)
    trat_message_at = Column(String)                      # when it was sent
    created = Column(String, nullable=False, default=now)
    closed_at = Column(String)
    number = Column(Integer)                              # RAT 4: the 4 (older RATs: read from the title)
    revision = Column(Integer, nullable=False, default=0, server_default="0")   # raised on every save
    updated = Column(String)                              # last saved in the editor, and by whom
    updated_by = Column(Integer, ForeignKey("users.id"))
    scores_changed = Column(String)                       # a question's scoring was adjusted at
    exported = Column(String)                             # the scores CSV was last downloaded at
    results = Column(Text)                                # archived: how the class answered (JSON, stats.py)
    delete_at = Column(String)                            # to be deleted then (UTC), unless kept


class RatChange(Base):
    __tablename__ = "rat_changes"
    id = Column(Integer, primary_key=True)
    rat_id = Column(String, ForeignKey("rats.id"), nullable=False, index=True)
    at = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))
    kind = Column(String, nullable=False)                 # text, scoring, unlock
    question_id = Column(String)
    summary = Column(Text, nullable=False)                # "Question 3: the text", "Question 3: scoring"
    old = Column(Text)
    new = Column(Text)
    reason = Column(Text)


class Audit(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True)
    at = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))     # none: the command line or the site itself
    what = Column(String, nullable=False)                 # course, user, staff, enrollment, rat
    key = Column(String, nullable=False, index=True)
    field = Column(String)                                # none: the thing was created or removed
    old = Column(Text)
    new = Column(Text)


class Build(Base):
    __tablename__ = "builds"
    id = Column(Integer, primary_key=True)
    rat_id = Column(String, ForeignKey("rats.id"), nullable=False)
    created = Column(String, nullable=False, default=now)
    layout = Column(String, nullable=False)
    state = Column(String, nullable=False)                # building, done, failed
    error = Column(Text)
    pdf = Column(String)                                  # file name under data/builds
    user_id = Column(Integer, ForeignKey("users.id"))


class Download(Base):
    __tablename__ = "downloads"
    id = Column(Integer, primary_key=True)
    build_id = Column(Integer, ForeignKey("builds.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    at = Column(String, nullable=False)


class Sheet(Base):
    __tablename__ = "sheets"
    sheet_id = Column(String, primary_key=True)
    rat_id = Column(String, ForeignKey("rats.id"), nullable=False, index=True)
    build_id = Column(Integer, ForeignKey("builds.id"))
    student_id = Column(String, ForeignKey("students.id"), nullable=False)
    qr = Column(String, nullable=False)
    seed = Column(String, nullable=False)                 # 64-bit, kept as text
    layout = Column(String, nullable=False)
    questions = Column(Text, nullable=False)              # JSON: [{position, question_id, options}]
    team = Column(String)                                 # as printed on the sheet


class Scan(Base):
    __tablename__ = "scans"
    id = Column(Integer, primary_key=True)
    sheet_id = Column(String, ForeignKey("sheets.sheet_id"), nullable=False, index=True)
    created = Column(String, nullable=False)
    image = Column(String)
    markers = Column(Integer)
    confirmed = Column(Boolean, nullable=False, default=False)
    page_id = Column(Integer, ForeignKey("pages.id"))
    blank = Column(Boolean, nullable=False, default=False)
    user_id = Column(Integer, ForeignKey("users.id"))


class Answer(Base):
    __tablename__ = "answers"
    sheet_id = Column(String, ForeignKey("sheets.sheet_id"), primary_key=True)
    position = Column(Integer, primary_key=True)
    states = Column(String)
    auto = Column(String)
    final = Column(String)
    source = Column(String, nullable=False)
    updated = Column(String, nullable=False)
    reason = Column(String)
    user_id = Column(Integer, ForeignKey("users.id"))


class Change(Base):
    __tablename__ = "changes"
    id = Column(Integer, primary_key=True)
    sheet_id = Column(String, nullable=False, index=True)
    position = Column(Integer)
    old = Column(String)
    new = Column(String)
    source = Column(String, nullable=False)
    at = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))


class Upload(Base):
    __tablename__ = "uploads"
    id = Column(Integer, primary_key=True)
    course_id = Column(String, ForeignKey("courses.id"), index=True)
    filename = Column(String, nullable=False)
    created = Column(String, nullable=False)
    pages = Column(Integer, nullable=False, default=0)
    done = Column(Integer, nullable=False, default=0)
    state = Column(String, nullable=False)                # reading, done, failed
    error = Column(Text)
    user_id = Column(Integer, ForeignKey("users.id"))


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("upload_id", "page"),)
    id = Column(Integer, primary_key=True)
    upload_id = Column(Integer, ForeignKey("uploads.id"), nullable=False)
    page = Column(Integer, nullable=False)
    outcome = Column(String, nullable=False)              # sheet, no_sheet, unreadable, unknown, duplicate
    sheet_id = Column(String)
    rat_id = Column(String, index=True)                   # the sheet's RAT; for other pages, the upload's
    markers = Column(Integer)
    message = Column(Text)
    image = Column(String)
    assigned = Column(String)                             # unreadable page: the sheet a TA said it is


class NoSheet(Base):
    __tablename__ = "no_sheet"
    sheet_id = Column(String, ForeignKey("sheets.sheet_id"), primary_key=True)
    kind = Column(String, nullable=False)                 # zero, score
    points = Column(Integer, nullable=False)
    at = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))


class TeamSheet(Base):
    __tablename__ = "team_sheets"
    __table_args__ = (UniqueConstraint("rat_id", "team"),)
    id = Column(Integer, primary_key=True)
    rat_id = Column(String, ForeignKey("rats.id"), nullable=False, index=True)
    team = Column(String, nullable=False)
    build_id = Column(Integer, ForeignKey("builds.id"))
    token_hash = Column(String, nullable=False, unique=True)     # sha256 of the token in the QR link
    code_hash = Column(String, nullable=False, unique=True)      # sha256 of the short code
    seed = Column(String, nullable=False)
    questions = Column(Text, nullable=False)              # JSON: [{position, question_id, options}]


class Scratch(Base):
    __tablename__ = "scratches"
    __table_args__ = (UniqueConstraint("team_sheet_id", "position", "attempt"),)
    id = Column(Integer, primary_key=True)
    team_sheet_id = Column(Integer, ForeignKey("team_sheets.id"), nullable=False, index=True)
    position = Column(Integer, nullable=False)
    attempt = Column(Integer, nullable=False)             # 1, 2, ... per question, voided ones included
    letter = Column(String, nullable=False)
    at = Column(String, nullable=False)
    device = Column(String)                               # the phone (a random id in a cookie)
    void_at = Column(String)
    void_by = Column(Integer, ForeignKey("users.id"))
    void_reason = Column(Text)


class TratScore(Base):
    __tablename__ = "trat_scores"
    rat_id = Column(String, ForeignKey("rats.id"), primary_key=True)
    student_id = Column(String, ForeignKey("students.id"), primary_key=True)
    points = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    at = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))


class ReviewHold(Base):
    __tablename__ = "review_holds"
    sheet_id = Column(String, ForeignKey("sheets.sheet_id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    until = Column(String, nullable=False)


T = Base.metadata.tables          # store.py: T["answers"], ...


class OldDatabase(RuntimeError):
    pass


def connect(path: str | Path) -> Engine:
    """The engine for a database file, migrated to the current schema."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi, _record):
        cur = dbapi.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    tables = set(inspect(engine).get_table_names())
    if tables and "alembic_version" not in tables:
        raise OldDatabase(f"{path} was made by a version of YARATS from before accounts and several RATs. "
                          "It holds test data only: delete it (or its folder) and start again.")
    if tables:
        _take_over_dev_revision(engine, path)
    upgrade(engine)
    return engine


def _take_over_dev_revision(engine: Engine, path: Path) -> None:
    """A database from development (DEV_HEAD and before; see SQUASHED): at DEV_HEAD it
    is stamped SQUASHED, the same schema; older, it is refused."""
    with engine.begin() as conn:
        version = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
        if version == DEV_HEAD:
            conn.exec_driver_sql("UPDATE alembic_version SET version_num = ?", (SQUASHED,))
        elif version is not None and version < SQUASHED:
            raise OldDatabase(
                f"{path} is at revision {version}, from while YARATS was being written. Start the site "
                "on it once with YARATS as of commit f53c064 (which brings it to revision 0012), then "
                "with this version. Or, if it holds test data only, delete it and start again.")


def upgrade(engine: Engine) -> None:
    """Run the migrations. SQLite changes most columns by copying the table, which
    foreign keys would block, so they are off while migrating (SQLite only switches
    them outside a transaction) and checked afterwards."""
    from alembic import command
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conn.commit()
        try:
            with conn.begin():
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")
            broken = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"migration left broken references: {broken[:5]}")
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
