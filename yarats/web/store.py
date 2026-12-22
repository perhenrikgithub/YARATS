"""Reads and writes for the website, on the tables in db.py (SQLAlchemy Core).

Rows come back as read-only mappings: row["field"]. Writes run in a transaction
under one lock (SQLite has one writer; several TAs and the upload worker share it).
Every change to an answer or a sheet's state goes into `changes`, with the user; a
RAT's text and scoring into `rat_changes` (log_rat_change); a tRAT scratch is its
own record (who or which phone, when, voided by whom and why); everything else that
staff change (courses, accounts, roles, the roster, RATs deleted or closed, the tRAT
opened or closed, tRAT scores set by hand) into `audit`. The write methods take the
user who made the change (None: the command line, or the site itself).
"""
from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.sqlite import insert as upsert
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError

from ..key import AnswerKey, KeyQuestion, KeySheet
from ..ratfile import Student as RosterStudent
from .db import T, connect, now

A, S, SH, CH = T["answers"], T["scans"], T["sheets"], T["changes"]
UP, PG, NS, RA, ST, US, BU, HO = (T["uploads"], T["pages"], T["no_sheet"], T["rats"], T["students"],
                                  T["users"], T["builds"], T["review_holds"])
CO, CS, IN, EN, RC = T["courses"], T["course_staff"], T["invites"], T["enrollments"], T["rat_changes"]
AU, TS, SC, TR, DL = T["audit"], T["team_sheets"], T["scratches"], T["trat_scores"], T["downloads"]
Row = RowMapping


class Store:
    def __init__(self, path: str | Path):
        self.engine = connect(path)
        self._lock = threading.Lock()

    def _all(self, q) -> list[Row]:
        with self.engine.connect() as c:
            return list(c.execute(q).mappings())

    def _one(self, q) -> Row | None:
        with self.engine.connect() as c:
            return c.execute(q).mappings().first()

    @contextmanager
    def _write(self) -> Iterator:
        """with self._write() as c: one transaction, one writer at a time."""
        with self._lock, self.engine.begin() as c:
            yield c

    @staticmethod
    def _log(c, sheet_id: str, position: int | None, old, new, source: str, at: str,
             user: int | None) -> None:
        c.execute(insert(CH).values(sheet_id=sheet_id, position=position, old=old, new=new, source=source,
                                    at=at, user_id=user))

    @staticmethod
    def _audit(c, what: str, key: str, field: str | None, old, new, user: int | None) -> None:
        def text(v):
            return None if v is None else str(v)
        c.execute(insert(AU).values(at=now(), user_id=user, what=what, key=key, field=field,
                                    old=text(old), new=text(new)))

    def _update_logged(self, c, table, what: str, key: str, where, fields: dict, user: int | None,
                       hidden: tuple[str, ...] = ()) -> None:
        """Update one row and log each field that changes (`hidden` ones as "(changed)")."""
        before = c.execute(select(table).where(where)).mappings().first()
        c.execute(update(table).where(where).values(**fields))
        for f, new in fields.items():
            old = before[f] if before is not None else None
            if old != new:
                if f in hidden:                      # a password hash: say that it changed, not what to
                    old, new = ("(set)" if old else None), "(changed)"
                self._audit(c, what, key, f, old, new, user)

    def note(self, what: str, key: str, new: str, user: int | None = None) -> None:
        """Log something done that changes no table (a RAT kept by the timer)."""
        with self._write() as c:
            self._audit(c, what, key, None, None, new, user)

    def audit(self, what: str | None = None, key: str | None = None) -> list[Row]:
        """The audit log, newest first, with who made each change (`name`)."""
        q = select(AU, US.c.name).outerjoin(US, US.c.id == AU.c.user_id).order_by(AU.c.id.desc())
        if what:
            q = q.where(AU.c.what == what)
        if key:
            q = q.where(AU.c.key == key)
        return self._all(q)

    # ---- courses -----------------------------------------------------------------
    def courses(self) -> list[Row]:
        return self._all(select(CO).order_by(CO.c.code, CO.c.semester.desc()))

    def course(self, course_id: str) -> Row | None:
        return self._one(select(CO).where(CO.c.id == course_id))

    def add_course(self, course_id: str, code: str, semester: str = "", name: str = "", institution: str = "",
                   programme: str = "", icon: str = "book", user: int | None = None) -> None:
        with self._write() as c:
            c.execute(insert(CO).values(id=course_id, code=code, semester=semester, name=name,
                                        institution=institution, programme=programme, icon=icon,
                                        created=now()))
            self._audit(c, "course", course_id, None, None, f"created: {code} {semester}".strip(), user)

    def update_course(self, course_id: str, user: int | None = None, **fields) -> None:
        with self._write() as c:
            self._update_logged(c, CO, "course", course_id, CO.c.id == course_id, fields, user)

    def courses_due(self) -> list[Row]:
        """Courses whose archiving or deletion time has come."""
        return self._all(select(CO).where(CO.c.end_at.is_not(None), CO.c.end_at <= now()))

    def course_files(self, course_id: str) -> dict[str, list]:
        """What a course has on disk: its sheet ids (scan images), page image
        prefixes, upload ids (PDFs) and build ids (build folders)."""
        rats = select(RA.c.id).where(RA.c.course_id == course_id)
        uploads = select(UP.c.id).where(UP.c.course_id == course_id)
        return {
            "sheets": [r["sheet_id"] for r in self._all(select(SH.c.sheet_id).where(SH.c.rat_id.in_(rats)))],
            "pages": [r["image"] for r in self._all(select(PG.c.image).where(
                PG.c.upload_id.in_(uploads) | PG.c.rat_id.in_(rats), PG.c.image.is_not(None)))],
            "uploads": [r["id"] for r in self._all(uploads)],
            "builds": [r["id"] for r in self._all(select(BU.c.id).where(BU.c.rat_id.in_(rats)))],
        }

    def _clear_course(self, c, course_id: str) -> None:
        """Everything about a course's students: sheets, scans, answers, the change
        log, uploads, builds and enrollments. Students on no other course go too."""
        rats = select(RA.c.id).where(RA.c.course_id == course_id)
        sheets = select(SH.c.sheet_id).where(SH.c.rat_id.in_(rats))
        uploads = select(UP.c.id).where(UP.c.course_id == course_id)
        pages = select(PG.c.id).where(PG.c.upload_id.in_(uploads) | PG.c.rat_id.in_(rats))
        students = [r[0] for r in c.execute(select(EN.c.student_id).where(EN.c.course_id == course_id))]
        for table in (HO, NS, A, CH):
            c.execute(delete(table).where(table.c.sheet_id.in_(sheets)))
        c.execute(delete(SC).where(SC.c.team_sheet_id.in_(select(TS.c.id).where(TS.c.rat_id.in_(rats)))))
        c.execute(delete(TS).where(TS.c.rat_id.in_(rats)))
        c.execute(delete(TR).where(TR.c.rat_id.in_(rats)))
        c.execute(delete(S).where(S.c.sheet_id.in_(sheets) | S.c.page_id.in_(pages)))
        c.execute(delete(PG).where(PG.c.id.in_(pages)))
        c.execute(delete(UP).where(UP.c.id.in_(uploads)))
        c.execute(delete(SH).where(SH.c.rat_id.in_(rats)))
        c.execute(delete(DL).where(DL.c.build_id.in_(select(BU.c.id).where(BU.c.rat_id.in_(rats)))))
        c.execute(delete(BU).where(BU.c.rat_id.in_(rats)))
        c.execute(delete(EN).where(EN.c.course_id == course_id))
        c.execute(delete(ST).where(ST.c.id.in_(students), ST.c.id.not_in(select(EN.c.student_id)),
                                   ST.c.id.not_in(select(SH.c.student_id))))

    def archive_course(self, course_id: str, results: dict[str, dict] | None = None) -> None:
        """Keep the course and its RATs (questions, options), read-only; remove
        everything about its students (_clear_course). Its admins keep their role (to
        look at it and copy its RATs); its TAs lose theirs, and an account left without
        a course is deleted (_drop_staff). `results`: per RAT id, how the class answered
        its questions (web/stats.py snapshot: counts, no names), kept in the RAT."""
        with self._write() as c:
            for rat_id, snap in (results or {}).items():
                c.execute(update(RA).where(RA.c.id == rat_id, RA.c.course_id == course_id)
                          .values(results=json.dumps(snap, ensure_ascii=False)))
            self._clear_course(c, course_id)
            self._audit(c, "course", course_id, None, None, "archived", None)
            c.execute(update(RA).where(RA.c.course_id == course_id).values(state="archived"))
            c.execute(update(CO).where(CO.c.id == course_id).values(
                archived_at=now(), end_action=None, end_at=None))
            self._drop_staff(c, course_id, ("ta",))

    def _drop_staff(self, c, course_id: str, roles: tuple[str, ...]) -> None:
        """Take a course's staff with these roles off it (logged); an account left without
        any course is deleted (_forget_if_courseless)."""
        gone = c.execute(select(CS.c.user_id, CS.c.role).where(CS.c.course_id == course_id,
                                                               CS.c.role.in_(roles))).all()
        c.execute(delete(CS).where(CS.c.course_id == course_id, CS.c.role.in_(roles)))
        for uid, role in gone:
            self._audit(c, "staff", f"{course_id}/{uid}", "role", role, None, None)
            self._forget_if_courseless(c, uid, None)

    def _forget_if_courseless(self, c, user_id: int, by: int | None) -> bool:
        """Delete an account that works on no course any more (not a site admin's): its
        name, e-mail and password go, and the logs then say "Deleted account". The row
        stays, since logs point to it. Adding the person to a course later makes a new
        account. True if it was deleted."""
        if c.execute(select(CS.c.course_id).where(CS.c.user_id == user_id).limit(1)).first():
            return False
        user = c.execute(select(US.c.site_admin, US.c.email).where(US.c.id == user_id)).first()
        if user is None or user.site_admin or user.email.endswith("@invalid"):
            return False
        c.execute(delete(IN).where(IN.c.user_id == user_id))
        c.execute(update(US).where(US.c.id == user_id).values(
            name="Deleted account", email=f"deleted-{user_id}@invalid", password_hash=None,
            active=False, site_admin=False))
        self._audit(c, "user", str(user_id), None, None,
                    "deleted (no course left): name, e-mail and password removed", by)
        return True

    def delete_course(self, course_id: str) -> None:
        """Remove a course and everything in it: its students' data (_clear_course),
        its RATs and staff roles (accounts left without a course are deleted)."""
        with self._write() as c:
            self._clear_course(c, course_id)
            c.execute(delete(RC).where(RC.c.rat_id.in_(select(RA.c.id).where(RA.c.course_id == course_id))))
            c.execute(delete(RA).where(RA.c.course_id == course_id))
            self._drop_staff(c, course_id, ("admin", "ta"))
            c.execute(delete(CO).where(CO.c.id == course_id))
            self._audit(c, "course", course_id, None, "the course and everything in it", "deleted", None)

    # ---- users and staff -----------------------------------------------------------
    def users(self) -> list[Row]:
        return self._all(select(US).order_by(US.c.name))

    def user(self, user_id: int) -> Row | None:
        return self._one(select(US).where(US.c.id == user_id))

    def user_by_email(self, email: str) -> Row | None:
        return self._one(select(US).where(func.lower(US.c.email) == email.strip().lower()))

    def add_user(self, email: str, name: str, password_hash: str | None = None,
                 site_admin: bool = False, by: int | None = None) -> int:
        values = dict(email=email.strip().lower(), name=name.strip(), password_hash=password_hash,
                      site_admin=site_admin, active=True, created=now())
        with self._write() as c:
            uid = c.execute(insert(US).values(**values)).inserted_primary_key[0]
            self._audit(c, "user", str(uid), None, None,
                        f"created: {values['email']}" + (" (site admin)" if site_admin else ""), by)
            return uid

    def update_user(self, user_id: int, by: int | None = None, **fields) -> None:
        with self._write() as c:
            self._update_logged(c, US, "user", str(user_id), US.c.id == user_id, fields, by,
                                hidden=("password_hash",))

    def roles(self, user_id: int) -> dict[str, str]:
        """Course id -> the user's role there ("admin" or "ta")."""
        return {r["course_id"]: r["role"] for r in self._all(select(CS).where(CS.c.user_id == user_id))}

    def all_roles(self) -> dict[int, list[Row]]:
        """User id -> the courses they work on: course_id, role, code, semester, archived_at."""
        out: dict[int, list[Row]] = {}
        for r in self._all(select(CS, CO.c.code, CO.c.semester, CO.c.archived_at)
                           .join(CO, CO.c.id == CS.c.course_id).order_by(CO.c.code, CO.c.semester)):
            out.setdefault(r["user_id"], []).append(r)
        return out

    def staff(self, course_id: str) -> list[Row]:
        """A course's staff: user fields plus `role`."""
        return self._all(select(US, CS.c.role).join(CS, CS.c.user_id == US.c.id)
                         .where(CS.c.course_id == course_id).order_by(CS.c.role, US.c.name))

    def set_role(self, course_id: str, user_id: int, role: str | None, by: int | None = None) -> bool:
        """Add someone to a course's staff, change their role, or (None) remove them.
        Removed from their last course, the account is deleted (_forget_if_courseless):
        returns True then."""
        with self._write() as c:
            mine = (CS.c.course_id == course_id) & (CS.c.user_id == user_id)
            old = c.execute(select(CS.c.role).where(mine)).scalar()
            c.execute(delete(CS).where(CS.c.course_id == course_id, CS.c.user_id == user_id))
            if role:
                c.execute(insert(CS).values(course_id=course_id, user_id=user_id, role=role))
            if old != role:
                self._audit(c, "staff", f"{course_id}/{user_id}", "role", old, role, by)
            return not role and self._forget_if_courseless(c, user_id, by)

    def add_invite(self, token_hash: str, user_id: int, expires: str, by: int) -> None:
        with self._write() as c:
            c.execute(insert(IN).values(token_hash=token_hash, user_id=user_id, expires=expires,
                                        created_by=by))

    def invite(self, token_hash: str) -> Row | None:
        return self._one(select(IN).where(IN.c.token_hash == token_hash, IN.c.expires > now()))

    def new_password(self, user_id: int, password_hash: str, by: int | None) -> None:
        """Set a password (from a link: `by` the user; adduser: None); every link of that
        user stops working, and every session they had ends."""
        with self._write() as c:
            self._update_logged(c, US, "user", str(user_id), US.c.id == user_id,
                                {"password_hash": password_hash}, by, hidden=("password_hash",))
            c.execute(delete(IN).where(IN.c.user_id == user_id))
            c.execute(update(US).where(US.c.id == user_id).values(session_gen=US.c.session_gen + 1))

    def end_sessions(self, user_id: int) -> None:
        """Every session of the user ends (signing out signs out everywhere)."""
        with self._write() as c:
            c.execute(update(US).where(US.c.id == user_id).values(session_gen=US.c.session_gen + 1))

    # ---- students ----------------------------------------------------------------
    def enrollments(self, course_id: str) -> dict[str, Row]:
        """Student id -> student fields plus team, section, active, for one course."""
        return {r["id"]: r for r in self._all(
            select(ST, EN.c.team, EN.c.section, EN.c.active).join(EN, EN.c.student_id == ST.c.id)
            .where(EN.c.course_id == course_id))}

    def save_students(self, course_id: str, students: Iterable[RosterStudent],
                      deactivate_others: bool = False, user: int | None = None) -> None:
        """Add or update a course's students (matched on id) and their teams. With
        deactivate_others, students not in the list are marked as having left the
        course (kept: their sheets and scores stay). What changes is logged.

        A student's name and login are shared by all their courses, so someone who is on
        another course too keeps the ones they have: one course's roster can't rename
        another's students."""
        at = now()
        students = list(students)
        with self._write() as c:
            before = {r["id"]: r for r in c.execute(
                select(ST, EN.c.team, EN.c.active).join(EN, EN.c.student_id == ST.c.id)
                .where(EN.c.course_id == course_id)).mappings()}
            elsewhere = {r[0] for r in c.execute(
                select(EN.c.student_id).where(EN.c.course_id != course_id).distinct())}
            for s in students:
                key = f"{course_id}/{s.id}"
                old = before.get(s.id)
                if old is None:
                    self._audit(c, "enrollment", key, None, None, f"joined: {s.name}, team {s.team or '-'}",
                                user)
                else:
                    shared = [] if s.id in elsewhere else [("name", old["name"], s.name),
                                                           ("login", old["login"], s.student_no or "")]
                    for field, was, now_ in (*shared, ("team", old["team"], s.team),
                                             ("active", old["active"], True)):
                        if was != now_:
                            self._audit(c, "enrollment", key, field, was, now_, user)
                person = upsert(ST).values(id=s.id, name=s.name, login=s.student_no or "", updated=at)
                c.execute(person.on_conflict_do_nothing(index_elements=["id"]) if s.id in elsewhere
                          else person.on_conflict_do_update(index_elements=["id"], set_={
                              "name": s.name, "login": s.student_no or "", "updated": at}))
                c.execute(upsert(EN).values(course_id=course_id, student_id=s.id, team=s.team, section="",
                                            active=True, updated=at)
                          .on_conflict_do_update(index_elements=["course_id", "student_id"], set_={
                              "team": s.team, "active": True, "updated": at}))
            if deactivate_others:
                ids = {s.id for s in students}
                for sid, old in before.items():
                    if sid not in ids and old["active"]:
                        self._audit(c, "enrollment", f"{course_id}/{sid}", "active", True, False, user)
                c.execute(update(EN).where(EN.c.course_id == course_id, EN.c.student_id.not_in(ids))
                          .values(active=False, updated=at))

    # ---- RATs, builds and answer keys -------------------------------------------
    def rats(self, course_id: str | None = None) -> list[Row]:
        q = select(RA).order_by(RA.c.created.desc())
        return self._all(q if course_id is None else q.where(RA.c.course_id == course_id))

    def rat(self, rat_id: str) -> Row | None:
        return self._one(select(RA).where(RA.c.id == rat_id))

    def save_rat(self, rat_id: str, course_id: str, title: str, date: str | None, data: dict,
                 state: str = "draft", number: int | None = None, user: int | None = None) -> None:
        text = json.dumps(data, ensure_ascii=False)
        with self._write() as c:
            c.execute(upsert(RA).values(id=rat_id, course_id=course_id, title=title, date=date, data=text,
                                        state=state, created=now(), number=number, updated=now(),
                                        updated_by=user)
                      .on_conflict_do_update(index_elements=["id"], set_={
                          "title": title, "date": date, "data": text, "number": number,
                          "revision": RA.c.revision + 1, "updated": now(), "updated_by": user}))

    def save_draft(self, rat_id: str, revision: int, title: str, date: str | None, number: int | None,
                   data: dict, user: int | None, settings: dict | None = None) -> int | None:
        """Save a RAT from the editor if nobody saved it since `revision`; returns the
        new revision, or None (someone else's save came first). `settings`: the tRAT's
        (has_trat), saved with it and logged when they change."""
        settings = settings or {}
        with self._write() as c:
            before = c.execute(select(RA).where(RA.c.id == rat_id)).mappings().first()
            done = c.execute(update(RA).where(RA.c.id == rat_id, RA.c.revision == revision).values(
                title=title, date=date, number=number, data=json.dumps(data, ensure_ascii=False),
                revision=revision + 1, updated=now(), updated_by=user, **settings))
            if not done.rowcount:
                return None
            for f, new in settings.items():
                if before is not None and before[f] != new:
                    self._audit(c, "rat", rat_id, f, before[f], new, user)
            return revision + 1

    def update_rat(self, rat_id: str, **fields) -> None:
        with self._write() as c:
            c.execute(update(RA).where(RA.c.id == rat_id).values(**fields))

    def save_rat_data(self, rat_id: str, data: dict, title: str, date: str | None, user: int | None,
                      **fields) -> int:
        """Store a RAT's document outside the editor's autosave (a scoring change);
        raises its revision so an editor open on the old one notices. Returns it."""
        with self._write() as c:
            c.execute(update(RA).where(RA.c.id == rat_id).values(
                data=json.dumps(data, ensure_ascii=False), title=title, date=date,
                revision=RA.c.revision + 1, updated=now(), updated_by=user, **fields))
            return c.execute(select(RA.c.revision).where(RA.c.id == rat_id)).scalar()

    def log_rat_change(self, rat_id: str, user: int | None, kind: str, summary: str,
                       question_id: str | None = None, old: str | None = None, new: str | None = None,
                       reason: str | None = None, merge_minutes: int = 0) -> None:
        """Log a change to a RAT. With `merge_minutes`, a change to the same thing by the
        same person shortly after the last one updates that entry (autosave while typing
        makes one entry, from the first old text to the last new one)."""
        at = now()
        with self._write() as c:
            if merge_minutes:
                since = (datetime.now(timezone.utc) - timedelta(minutes=merge_minutes)).isoformat(
                    timespec="seconds")
                last = c.execute(select(RC).where(RC.c.rat_id == rat_id).order_by(RC.c.id.desc())
                                 .limit(1)).mappings().first()
                if (last and last["user_id"] == user and last["kind"] == kind and last["summary"] == summary
                        and last["question_id"] == question_id and last["at"] >= since):
                    c.execute(update(RC).where(RC.c.id == last["id"]).values(new=new, at=at))
                    return
            c.execute(insert(RC).values(rat_id=rat_id, at=at, user_id=user, kind=kind, summary=summary,
                                        question_id=question_id, old=old, new=new, reason=reason))

    def rat_changes(self, rat_id: str) -> list[Row]:
        """A RAT's change log, newest first, with who made each change."""
        return self._all(select(RC, US.c.name).outerjoin(US, US.c.id == RC.c.user_id)
                         .where(RC.c.rat_id == rat_id).order_by(RC.c.id.desc()))

    def discard_sheets(self, rat_id: str) -> list[int]:
        """Throw away a RAT's built sheets (none answered): back to a draft. Returns
        the build ids (their folders go too)."""
        sheets = select(SH.c.sheet_id).where(SH.c.rat_id == rat_id)
        with self._write() as c:
            if c.execute(select(A.c.sheet_id).where(A.c.sheet_id.in_(sheets)).limit(1)).first() or \
                    c.execute(select(NS.c.sheet_id).where(NS.c.sheet_id.in_(sheets)).limit(1)).first():
                raise ValueError(f"RAT {rat_id} has answers")
            if self._has_scratches(c, rat_id):
                raise ValueError(f"RAT {rat_id} has tRAT scratches")
            builds = [r[0] for r in c.execute(select(BU.c.id).where(BU.c.rat_id == rat_id))]
            for table in (HO, CH):
                c.execute(delete(table).where(table.c.sheet_id.in_(sheets)))
            c.execute(delete(SH).where(SH.c.rat_id == rat_id))
            c.execute(delete(TS).where(TS.c.rat_id == rat_id))
            c.execute(delete(TR).where(TR.c.rat_id == rat_id))
            c.execute(delete(DL).where(DL.c.build_id.in_(builds)))
            c.execute(delete(BU).where(BU.c.rat_id == rat_id))
            c.execute(update(RA).where(RA.c.id == rat_id).values(state="draft", trat_state=None))
            return builds

    def delete_rat(self, rat_id: str, user: int | None = None, note: str = "deleted (a draft)") -> list[int]:
        """Remove a RAT that has no sheets (a draft, or one whose sheets were just
        discarded) and its builds; returns the build ids. `note` is what the audit log says."""
        with self._write() as c:
            if c.execute(select(SH.c.sheet_id).where(SH.c.rat_id == rat_id).limit(1)).first():
                raise ValueError(f"RAT {rat_id} has sheets")
            title = c.execute(select(RA.c.title).where(RA.c.id == rat_id)).scalar()
            self._audit(c, "rat", rat_id, None, title, note, user)
            builds = [r[0] for r in c.execute(select(BU.c.id).where(BU.c.rat_id == rat_id))]
            c.execute(delete(DL).where(DL.c.build_id.in_(builds)))
            c.execute(delete(BU).where(BU.c.rat_id == rat_id))
            c.execute(delete(RC).where(RC.c.rat_id == rat_id))
            c.execute(delete(RA).where(RA.c.id == rat_id))
            return builds

    def set_rat_delete(self, rat_id: str, at: str | None, user: int | None = None) -> None:
        """Ask for a RAT to be deleted at `at` (UTC, ISO), or (None) keep it; logged."""
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id, {"delete_at": at}, user)

    def rats_due(self) -> list[Row]:
        """RATs whose deletion time has come."""
        return self._all(select(RA).where(RA.c.delete_at.is_not(None), RA.c.delete_at <= now()))

    def set_rat_state(self, rat_id: str, state: str, user: int | None = None) -> None:
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id,
                                {"state": state, "closed_at": now() if state == "closed" else None}, user)

    def new_build(self, rat_id: str, layout: str, user: int | None = None) -> int:
        with self._write() as c:
            return c.execute(insert(BU).values(rat_id=rat_id, layout=layout, state="building", created=now(),
                                               user_id=user)).inserted_primary_key[0]

    def finish_build(self, build_id: int, state: str, pdf: str | None = None,
                     error: str | None = None) -> None:
        with self._write() as c:
            c.execute(update(BU).where(BU.c.id == build_id).values(state=state, pdf=pdf, error=error))

    def build_sheet_count(self, build_id: int) -> int:
        """How many sheets a build made."""
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(SH).where(SH.c.build_id == build_id)).scalar()

    def builds(self, rat_id: str) -> list[Row]:
        """A RAT's builds, newest first."""
        return self._all(select(BU).where(BU.c.rat_id == rat_id).order_by(BU.c.id.desc()))

    def add_download(self, build_id: int, user: int | None) -> None:
        with self._write() as c:
            c.execute(insert(DL).values(build_id=build_id, user_id=user, at=now()))

    def downloads(self, rat_id: str) -> list[Row]:
        """Who downloaded a RAT's sheets, and when (with the build), newest first."""
        return self._all(select(DL, US.c.name).join(BU, BU.c.id == DL.c.build_id)
                         .outerjoin(US, US.c.id == DL.c.user_id)
                         .where(BU.c.rat_id == rat_id).order_by(DL.c.id.desc()))

    def build(self, build_id: int) -> Row | None:
        return self._one(select(BU).where(BU.c.id == build_id))

    def fail_unfinished_builds(self) -> None:
        """Builds that were running when the server stopped."""
        with self._write() as c:
            c.execute(update(BU).where(BU.c.state == "building")
                      .values(state="failed", error="The server stopped during the build. Build again."))

    def save_key(self, key: AnswerKey, build_id: int | None = None, add: bool = False) -> None:
        """The answer key of a RAT's sheets: replaces any earlier key of that RAT
        (only allowed while none of its sheets has answers; the caller checks), or
        with `add`, adds sheets to it (students who joined after the build)."""
        with self._write() as c:
            if not add:
                c.execute(delete(SH).where(SH.c.rat_id == key.rat_id))
            for s in key.sheets:
                c.execute(insert(SH).values(
                    sheet_id=s.sheet_id, rat_id=key.rat_id, build_id=build_id, student_id=s.student.id,
                    qr=s.qr, seed=str(s.seed), layout=key.layout, team=s.student.team,
                    questions=json.dumps([{"position": q.position, "question_id": q.question_id,
                                           "options": q.options} for q in s.questions])))

    def answer_key(self, rat_id: str) -> AnswerKey:
        """A RAT's answer key, each student with the team printed on their sheet (sheets
        from before that was kept: their team in the course now)."""
        rows = self._all(select(SH.c.sheet_id, SH.c.qr, SH.c.student_id, SH.c.seed, SH.c.layout,
                                SH.c.questions, ST.c.name, ST.c.login,
                                func.coalesce(SH.c.team, EN.c.team).label("team"))
                         .join(ST, ST.c.id == SH.c.student_id).join(RA, RA.c.id == SH.c.rat_id)
                         .outerjoin(EN, (EN.c.student_id == SH.c.student_id)
                                    & (EN.c.course_id == RA.c.course_id))
                         .where(SH.c.rat_id == rat_id))
        sheets = [KeySheet(r["sheet_id"], r["qr"],
                           RosterStudent(r["student_id"], r["name"], r["login"], r["team"]), int(r["seed"]),
                           [KeyQuestion(q["position"], q["question_id"], q["options"])
                            for q in json.loads(r["questions"])]) for r in rows]
        layout = rows[0]["layout"] if rows else "v2"
        sheets.sort(key=lambda s: (s.student.team_sort_key, s.student.name))
        return AnswerKey(rat_id, layout, sheets)

    def rat_of_sheet(self, sheet_id: str) -> str | None:
        """The RAT a sheet id belongs to (sheet ids are unique across RATs and courses)."""
        row = self._one(select(SH.c.rat_id).where(SH.c.sheet_id == sheet_id))
        return row["rat_id"] if row else None

    def rat_has_answers(self, rat_id: str) -> bool:
        return self._one(select(A.c.sheet_id).join(SH, SH.c.sheet_id == A.c.sheet_id)
                         .where(SH.c.rat_id == rat_id).limit(1)) is not None

    # ---- answers and scans ------------------------------------------------------
    def answers(self, sheet_id: str) -> dict[int, Row]:
        return {r["position"]: r for r in self._all(select(A).where(A.c.sheet_id == sheet_id))}

    def all_answers(self, rat_id: str) -> dict[str, dict[int, Row]]:
        """Every sheet's answers of one RAT: sheet id -> position -> row."""
        out: dict[str, dict[int, Row]] = {}
        for r in self._all(select(A).join(SH, SH.c.sheet_id == A.c.sheet_id).where(SH.c.rat_id == rat_id)):
            out.setdefault(r["sheet_id"], {})[r["position"]] = r
        return out

    def latest_scans(self, rat_id: str) -> dict[str, Row]:
        """Every sheet's newest scan, for one RAT."""
        newest = (select(func.max(S.c.id)).join(SH, SH.c.sheet_id == S.c.sheet_id)
                  .where(SH.c.rat_id == rat_id).group_by(S.c.sheet_id))
        return {r["sheet_id"]: r for r in self._all(select(S).where(S.c.id.in_(newest)))}

    def latest_scan(self, sheet_id: str) -> Row | None:
        return self._one(select(S).where(S.c.sheet_id == sheet_id).order_by(S.c.id.desc()).limit(1))

    def changes(self, sheet_id: str) -> list[Row]:
        return self._all(select(CH, US.c.name.label("user_name")).outerjoin(US, US.c.id == CH.c.user_id)
                         .where(CH.c.sheet_id == sheet_id).order_by(CH.c.id.desc()))

    def save_scan(self, sheet_id: str, image: str, markers: int,
                  rows: list[tuple[int, str, str, str]], *, page_id: int | None = None,
                  blank: bool = False, confirmed: bool = False,
                  finals: dict[int, str | None] | None = None, user: int | None = None) -> int:
        """Store a scan and replace the sheet's answers with what it read.
        rows: (position, states, auto, reason) where auto is a letter, "review" or
        "blank". A row's final answer is its auto letter (none for "review"), unless
        `finals` gives it. A sheet marked without a scan (no_sheet) loses that mark."""
        at = now()
        finals = finals or {}
        with self._write() as c:
            old = {r["position"]: r for r in c.execute(select(A).where(A.c.sheet_id == sheet_id)).mappings()}
            scan_id = c.execute(insert(S).values(sheet_id=sheet_id, created=at, image=image, markers=markers,
                                                 page_id=page_id, blank=blank, confirmed=confirmed,
                                                 user_id=user)).inserted_primary_key[0]
            for pos, states, auto, reason in rows:
                final = finals[pos] if pos in finals else (None if auto == "review" else auto)
                source = old[pos]["source"] if pos in finals and pos in old else "scan"
                c.execute(upsert(A).values(sheet_id=sheet_id, position=pos, states=states, auto=auto,
                                           final=final, source=source, updated=at, reason=reason or None,
                                           user_id=user)
                          .on_conflict_do_update(index_elements=["sheet_id", "position"], set_={
                              "states": states, "auto": auto, "final": final, "source": source,
                              "updated": at, "reason": reason or None, "user_id": user}))
                prev = old[pos]["final"] if pos in old else None
                if pos not in old or prev != final:
                    self._log(c, sheet_id, pos, prev, final, "scan", at, user)
            self._clear_no_sheet(c, sheet_id, at, user)
            return scan_id

    def set_answer(self, sheet_id: str, position: int, value: str, source: str,
                   user: int | None = None) -> None:
        at = now()
        with self._write() as c:
            row = c.execute(select(A).where(A.c.sheet_id == sheet_id, A.c.position == position)
                            ).mappings().first()
            if row:
                c.execute(update(A).where(A.c.sheet_id == sheet_id, A.c.position == position)
                          .values(final=value, source=source, updated=at, user_id=user))
            else:
                c.execute(insert(A).values(sheet_id=sheet_id, position=position, final=value, source=source,
                                           updated=at, user_id=user))
            self._log(c, sheet_id, position, row["final"] if row else None, value, source, at, user)

    def forget_images(self, sheet_ids: Iterable[str]) -> None:
        with self._write() as c:
            c.execute(update(S).where(S.c.sheet_id.in_(list(sheet_ids))).values(image=None))

    def accept(self, sheet_id: str, user: int | None = None) -> None:
        """A TA accepts a flagged sheet (every row answered); their review hold ends."""
        with self._write() as c:
            scan = c.execute(select(S.c.id).where(S.c.sheet_id == sheet_id).order_by(S.c.id.desc())
                             .limit(1)).first()
            if scan:
                c.execute(update(S).where(S.c.id == scan.id).values(confirmed=True))
                self._log(c, sheet_id, None, None, "accepted", "ta", now(), user)
            c.execute(delete(HO).where(HO.c.sheet_id == sheet_id))

    # ---- sheets without a scan --------------------------------------------------
    def no_sheet(self, rat_id: str) -> dict[str, Row]:
        return {r["sheet_id"]: r for r in self._all(
            select(NS).join(SH, SH.c.sheet_id == NS.c.sheet_id).where(SH.c.rat_id == rat_id))}

    def set_no_sheet(self, sheet_id: str, kind: str, points: int, user: int | None = None) -> None:
        """A sheet that never came in: given 0 ("absent"; "zero" from before is the same),
        or a score entered by hand ("score")."""
        at = now()
        with self._write() as c:
            c.execute(upsert(NS).values(sheet_id=sheet_id, kind=kind, points=points, at=at, user_id=user)
                      .on_conflict_do_update(index_elements=["sheet_id"], set_={
                          "kind": kind, "points": points, "at": at, "user_id": user}))
            what = {"absent": "no sheet: given 0", "zero": "no sheet: given 0"}.get(
                kind, f"sheet missing: score {points} entered by hand")
            self._log(c, sheet_id, None, None, what, "ta", at, user)

    def clear_no_sheet(self, sheet_id: str, user: int | None = None) -> None:
        with self._write() as c:
            self._clear_no_sheet(c, sheet_id, now(), user, "undone")

    def _clear_no_sheet(self, c, sheet_id: str, at: str, user: int | None,
                        why: str = "replaced by a scan") -> None:
        if c.execute(delete(NS).where(NS.c.sheet_id == sheet_id)).rowcount:
            self._log(c, sheet_id, None, None, f"no-sheet mark {why}", "ta", at, user)

    # ---- uploads and pages --------------------------------------------------------
    def new_upload(self, course_id: str, filename: str, pages: int, user: int | None = None) -> int:
        with self._write() as c:
            return c.execute(insert(UP).values(course_id=course_id, filename=filename, created=now(),
                                               pages=pages, state="reading",
                                               user_id=user)).inserted_primary_key[0]

    def upload(self, upload_id: int) -> Row | None:
        return self._one(select(UP).where(UP.c.id == upload_id))

    def uploads(self, course_ids: Iterable[str] | None = None) -> list[Row]:
        """Uploads, newest first (only those of `course_ids`, if given)."""
        q = select(UP).order_by(UP.c.id.desc())
        return self._all(q if course_ids is None else q.where(UP.c.course_id.in_(list(course_ids))))

    def upload_progress(self, upload_id: int, done: int, state: str = "reading",
                        error: str | None = None) -> None:
        with self._write() as c:
            c.execute(update(UP).where(UP.c.id == upload_id).values(done=done, state=state, error=error))

    def upload_rats(self, upload_id: int) -> list[str]:
        """The RATs an upload's sheets belong to, most pages first."""
        rows = self._all(select(PG.c.rat_id, func.count()).where(PG.c.upload_id == upload_id,
                                                                 PG.c.rat_id.is_not(None))
                         .group_by(PG.c.rat_id).order_by(func.count().desc()))
        return [r["rat_id"] for r in rows]

    def add_page(self, upload_id: int, page: int, outcome: str, sheet_id: str | None = None,
                 markers: int | None = None, message: str = "", image: str | None = None,
                 rat_id: str | None = None) -> int:
        values = dict(outcome=outcome, sheet_id=sheet_id, markers=markers, message=message, image=image,
                      rat_id=rat_id)
        with self._write() as c:
            c.execute(upsert(PG).values(upload_id=upload_id, page=page, **values)
                      .on_conflict_do_update(index_elements=["upload_id", "page"], set_=values))
            return c.execute(select(PG.c.id).where(PG.c.upload_id == upload_id, PG.c.page == page)).scalar()

    def page(self, page_id: int) -> Row | None:
        return self._one(select(PG).where(PG.c.id == page_id))

    def pages(self, outcome: str | None = None, rat_id: str | None = None, upload_id: int | None = None,
              course_id: str | None = None) -> list[Row]:
        """Pages, optionally of one outcome, upload, or RAT. With `course_id` too, also
        the pages of that course's uploads that belong to no RAT (an upload in which
        no sheet could be identified)."""
        q = select(PG).order_by(PG.c.upload_id, PG.c.page)
        if outcome:
            q = q.where(PG.c.outcome == outcome)
        if upload_id is not None:
            q = q.where(PG.c.upload_id == upload_id)
        if rat_id is not None:
            mine = PG.c.rat_id == rat_id
            if course_id is not None:
                of_course = select(UP.c.id).where(UP.c.course_id == course_id)
                stray = PG.c.rat_id.is_(None) & PG.c.upload_id.in_(of_course)
                mine = mine | stray
            q = q.where(mine)
        return self._all(q)

    def set_page(self, page_id: int, **fields) -> None:
        with self._write() as c:
            c.execute(update(PG).where(PG.c.id == page_id).values(**fields))

    def set_upload_pages_rat(self, upload_id: int, rat_id: str) -> None:
        """Pages of an upload that hold no identified sheet belong to the upload's RAT."""
        with self._write() as c:
            c.execute(update(PG).where(PG.c.upload_id == upload_id, PG.c.rat_id.is_(None))
                      .values(rat_id=rat_id))

    def assigned_pages(self, rat_id: str) -> dict[str, Row]:
        """Sheet id -> the newest unreadable page a TA said is that sheet's (shown
        beside the sheet for entering it by hand when it couldn't be read again)."""
        rows = self._all(select(PG).join(SH, SH.c.sheet_id == PG.c.assigned)
                         .where(SH.c.rat_id == rat_id).order_by(PG.c.id))
        return {r["assigned"]: r for r in rows}

    def rat_images(self, rat_id: str) -> tuple[list[str], list[Row]]:
        """For closing a RAT: its sheet ids and its pages (with images)."""
        sheets = [r["sheet_id"] for r in self._all(select(SH.c.sheet_id).where(SH.c.rat_id == rat_id))]
        return sheets, self.pages(rat_id=rat_id)

    def forget_page_images(self, page_ids: Iterable[int]) -> None:
        with self._write() as c:
            c.execute(update(PG).where(PG.c.id.in_(list(page_ids))).values(image=None))

    def open_upload_rats(self, upload_id: int) -> bool:
        """Whether an upload still has pages of a RAT that isn't closed (or of none)."""
        q = (select(PG.c.id).outerjoin(RA, RA.c.id == PG.c.rat_id)
             .where(PG.c.upload_id == upload_id, (RA.c.state.is_(None)) | (RA.c.state != "closed")).limit(1))
        return self._one(q) is not None

    # ---- the tRAT ------------------------------------------------------------------------
    def team_sheets(self, rat_id: str) -> list[Row]:
        return self._all(select(TS).where(TS.c.rat_id == rat_id).order_by(TS.c.id))

    def team_sheet(self, team_sheet_id: int) -> Row | None:
        return self._one(select(TS).where(TS.c.id == team_sheet_id))

    def team_sheet_by_hash(self, digest: str) -> Row | None:
        """The team sheet whose link token or short code has this hash."""
        return self._one(select(TS).where((TS.c.token_hash == digest) | (TS.c.code_hash == digest)))

    def save_team_sheets(self, rat_id: str, build_id: int | None, cards: list[dict],
                         add: bool = False) -> None:
        """A RAT's team sheets ({team, token_hash, code_hash, seed, questions}), replacing
        earlier ones (only while none of them has a scratch), or with `add`, more of them
        (teams that had none: students who joined late)."""
        with self._write() as c:
            if not add:
                if self._has_scratches(c, rat_id):
                    raise ValueError("the team sheets have scratches already")
                c.execute(delete(TS).where(TS.c.rat_id == rat_id))
            for card in cards:
                c.execute(insert(TS).values(rat_id=rat_id, build_id=build_id, **card))

    @staticmethod
    def _has_scratches(c, rat_id: str) -> bool:
        q = select(SC.c.id).join(TS, TS.c.id == SC.c.team_sheet_id).where(TS.c.rat_id == rat_id).limit(1)
        return c.execute(q).first() is not None

    def has_scratches(self, rat_id: str) -> bool:
        with self.engine.connect() as c:
            return self._has_scratches(c, rat_id)

    def scratches(self, rat_id: str | None = None, team_sheet_id: int | None = None) -> list[Row]:
        """Scratches of a RAT's cards or of one card, in order (card, question, attempt),
        with the name of the TA who voided one (`void_name`)."""
        VB = US.alias("void_user")
        q = (select(SC, VB.c.name.label("void_name")).outerjoin(VB, VB.c.id == SC.c.void_by)
             .order_by(SC.c.team_sheet_id, SC.c.position, SC.c.attempt))
        if team_sheet_id is not None:
            q = q.where(SC.c.team_sheet_id == team_sheet_id)
        if rat_id is not None:
            q = q.where(SC.c.team_sheet_id.in_(select(TS.c.id).where(TS.c.rat_id == rat_id)))
        return self._all(q)

    def scratch_counts(self, team_sheet_id: int) -> tuple[int, int, int]:
        """(scratches, the last one's id, voided ones) on a card: any scratch or void
        changes them (a void can't be undone). What a phone's card version is made of."""
        with self.engine.connect() as c:
            return tuple(c.execute(select(func.count(), func.coalesce(func.max(SC.c.id), 0),
                                          func.count(SC.c.void_at))
                                   .where(SC.c.team_sheet_id == team_sheet_id)).one())

    def scratch(self, team_sheet_id: int, position: int, letter: str, winning: set[str], seen: int,
                device: str | None = None) -> str:
        """Make a scratch if it may be made, in one transaction. Returns "right" or
        "wrong", or why it wasn't made: "closed" (the tRAT isn't open),
        "repeat" (that letter is scratched already), "found" (the question's answer is
        found already) or "stale" (`seen`, the number of scratches on the question the
        phone knew of, voided ones included, is out of date: another phone came first)."""
        with self._write() as c:
            state = c.execute(select(RA.c.trat_state).join(TS, TS.c.rat_id == RA.c.id)
                              .where(TS.c.id == team_sheet_id)).scalar()
            if state != "open":
                return "closed"
            rows = c.execute(select(SC.c.letter, SC.c.void_at).where(
                SC.c.team_sheet_id == team_sheet_id, SC.c.position == position)).all()
            live = [r.letter for r in rows if r.void_at is None]
            if letter in live:
                return "repeat"
            if any(x in winning for x in live):
                return "found"
            if seen != len(rows):
                return "stale"
            try:
                with c.begin_nested():
                    c.execute(insert(SC).values(team_sheet_id=team_sheet_id, position=position,
                                                attempt=len(rows) + 1, letter=letter, at=now(),
                                                device=device))
            except IntegrityError:                   # another writer (process) made that attempt
                return "stale"
            return "right" if letter in winning else "wrong"

    def scratches_by_id(self, ids: Iterable[int]) -> list[Row]:
        """Scratches with their card's RAT and team."""
        return self._all(select(SC, TS.c.rat_id, TS.c.team).join(TS, TS.c.id == SC.c.team_sheet_id)
                         .where(SC.c.id.in_(list(ids))))

    def void_scratch(self, scratch_id: int, reason: str, user: int | None) -> Row | None:
        """Void a scratch (a mis-tap): it no longer counts, and the letter may be scratched
        again. Logged with who and why. Returns the scratch (None: no such scratch)."""
        with self._write() as c:
            row = c.execute(select(SC, TS.c.rat_id, TS.c.team).join(TS, TS.c.id == SC.c.team_sheet_id)
                            .where(SC.c.id == scratch_id)).mappings().first()
            if row is None or row["void_at"]:
                return row
            c.execute(update(SC).where(SC.c.id == scratch_id).values(void_at=now(), void_by=user,
                                                                      void_reason=reason))
            self._audit(c, "scratch", f"{row['rat_id']}/{row['team']}", f"question {row['position']}",
                        row["letter"], f"voided: {reason}", user)
            return row

    def set_trat_state(self, rat_id: str, state: str | None, user: int | None = None) -> None:
        """Opening the tRAT starts its clock (`trat_opened_at`) again."""
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id, {"trat_state": state}, user)
            if state == "open":
                c.execute(update(RA).where(RA.c.id == rat_id).values(trat_opened_at=now()))

    def close_trat_by_itself(self, rat_id: str, opened_at: str) -> bool:
        """Close a tRAT by itself (its time is up, or every team is done), if it is still the
        same opening; True if this closed it."""
        with self._write() as c:
            done = c.execute(update(RA).where(RA.c.id == rat_id, RA.c.trat_state == "open",
                                              RA.c.trat_opened_at == opened_at)
                             .values(trat_state="closed")).rowcount
            if done:
                self._audit(c, "rat", rat_id, "trat_state", "open", "closed", None)
            return bool(done)

    def set_trat_timer(self, rat_id: str, minutes: int | None, autoclose: bool, when_done: bool = False,
                       user: int | None = None) -> None:
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id,
                                {"trat_minutes": minutes, "trat_autoclose": autoclose,
                                 "trat_close_when_done": when_done}, user)

    def set_trat_message(self, rat_id: str, text: str | None, user: int | None = None) -> None:
        """The line shown on the teams' phones (None: none), stamped with when it was sent."""
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id, {"trat_message": text}, user)
            c.execute(update(RA).where(RA.c.id == rat_id).values(trat_message_at=now() if text else None))

    def set_in_scores(self, rat_id: str, in_scores: bool, user: int | None = None) -> None:
        with self._write() as c:
            self._update_logged(c, RA, "rat", rat_id, RA.c.id == rat_id, {"in_scores": in_scores}, user)

    def trat_scores(self, rat_id: str) -> dict[str, Row]:
        """Student id -> their tRAT score set by hand (with who set it, `name`)."""
        rows = self._all(select(TR, US.c.name).outerjoin(US, US.c.id == TR.c.user_id)
                         .where(TR.c.rat_id == rat_id))
        return {r["student_id"]: r for r in rows}

    def set_trat_score(self, rat_id: str, student_id: str, points: int | None, reason: str = "",
                       user: int | None = None) -> None:
        """Set a student's tRAT score by hand, or (None) go back to the team's score."""
        with self._write() as c:
            mine = (TR.c.rat_id == rat_id) & (TR.c.student_id == student_id)
            old = c.execute(select(TR.c.points).where(mine)).scalar()
            c.execute(delete(TR).where(mine))
            if points is not None:
                c.execute(insert(TR).values(rat_id=rat_id, student_id=student_id, points=points,
                                            reason=reason, at=now(), user_id=user))
            if old != points or points is not None:
                self._audit(c, "trat_score", f"{rat_id}/{student_id}", "points", old,
                            "the team's score" if points is None else f"{points}: {reason}", user)

    # ---- review holds ----------------------------------------------------------------
    def hold(self, sheet_id: str, user: int, minutes: int = 10) -> None:
        until = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._write() as c:
            c.execute(upsert(HO).values(sheet_id=sheet_id, user_id=user, until=until)
                      .on_conflict_do_update(index_elements=["sheet_id"],
                                             set_={"user_id": user, "until": until}))

    def holds(self) -> dict[str, Row]:
        """Sheet id -> who has it open (holds that haven't run out), with their name."""
        rows = self._all(select(HO, US.c.name).join(US, US.c.id == HO.c.user_id).where(HO.c.until > now()))
        return {r["sheet_id"]: r for r in rows}

