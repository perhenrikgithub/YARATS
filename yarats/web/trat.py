"""The tRAT in the site: team cards, scratching, and the team's score per student
(docs/website.md, The tRAT).

A RAT with a tRAT (`has_trat`, decided while a draft) gets its team sheets with its
students' sheets, in the same PDF (builds.py): one per team on those sheets, each with
a link token (in its QR code) and a short code (the sheet-id format, to type at /t).
Only their hashes are stored; the PDF holds the originals. Rebuilding replaces them
while nothing is scratched.

A TA opens the tRAT; while it is open, anyone with a team's link can scratch on that
team's card, from any number of phones. The live view counts the time up from the
opening; with a time limit (`trat_minutes`), the phones count down to it and stay at
00:00 once it is reached, and with `trat_autoclose` the tRAT closes then (checked
whenever a phone or the live view asks, so within a poll of the limit). A team is done
once every question's answer is found; the live view counts the teams that are done,
and with `trat_close_when_done` the tRAT closes once every team is done (checked after
each scratch and whenever the live view asks). The staff can send the phones a line
(`trat_message`, at most MESSAGE_LENGTH characters: "5 minutes left"); every phone shows
it, whatever the tRAT's state, from its next poll until it is replaced or cleared. The
server decides every scratch
(Store.scratch): a scratch the phone made without knowing of another phone's newer
one is refused, and the phone is shown the card as it is now. Before the tRAT is
opened and after it is closed, the link shows no card. A tRAT can be cancelled (no
time, the network down): then it doesn't count, and each student's iRAT score counts
for it instead.

A student's tRAT score, once the tRAT is closed (or cancelled):
    set by hand (trat_scores)   that score, whatever else holds
    tRAT cancelled              their iRAT score (scaled to the tRAT's maximum), once
                                their sheet is finished
    given 0 on the iRAT         0 (no sheet came in)
    otherwise                   their team's score: the team printed on their iRAT sheet
"""
from __future__ import annotations

import hashlib
import json
import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timezone

from ..key import KeyQuestion
from ..ratfile import Student
from ..sheet_ids import is_valid, new_sheet_id, normalise
from ..trat import CardGrade, TeamCard, grade_card
from .rats import RatView
from .store import Row, Store

TOKEN_CHARS = string.ascii_letters + string.digits      # no "-" or "_": they would need escaping in LaTeX
TOKEN_LENGTH = 22                                       # about 131 bits
MESSAGE_LENGTH = 140                                    # one line on a phone, two at most


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def new_credentials() -> tuple[str, str]:
    """(link token, short code) for a new team sheet."""
    return "".join(secrets.choice(TOKEN_CHARS) for _ in range(TOKEN_LENGTH)), new_sheet_id()


def lookup_key(credential: str) -> str | None:
    """What a link or a typed code is stored as (its hash); None if it can't be either."""
    credential = credential.strip()
    if len(credential) == TOKEN_LENGTH and all(ch in TOKEN_CHARS for ch in credential):
        return digest(credential)
    if is_valid(credential):
        return digest(normalise(credential))
    return None


def clean_message(text: str) -> str:
    """A message for the phones as one line: every run of spaces, tabs and line breaks
    becomes one space."""
    return " ".join(text.split())


def card_of(row: Row) -> TeamCard:
    return TeamCard(row["team"], int(row["seed"]), [KeyQuestion(q["position"], q["question_id"], q["options"])
                                                    for q in json.loads(row["questions"])])


def team_order(team: str) -> tuple:
    return Student("", "", "", team).team_sort_key


@dataclass
class Card:
    """A team sheet with its scratches and grade."""
    row: Row
    card: TeamCard
    scratches: list[Row]          # every scratch, voided ones too, in order
    grade: CardGrade
    rows: list[dict]              # per question: n, its scratches (with "right"), found, point, counts

    @property
    def id(self) -> int:
        return self.row["id"]

    @property
    def team(self) -> str:
        return self.row["team"]

    @property
    def devices(self) -> int:
        return len({s["device"] for s in self.scratches if s["device"]})

    @property
    def done(self) -> bool:
        """Every question's answer is found: the team has nothing left to scratch."""
        return bool(self.rows) and all(r["found"] for r in self.rows)

    @property
    def done_at(self) -> str | None:
        """When the team found its last answer (None while not done)."""
        if not self.done:
            return None
        return max(next(s["at"] for s in r["scratches"] if s["right"] and s["void_at"] is None)
                   for r in self.rows)


class Trat:
    def __init__(self, store: Store):
        self.store = store

    # ---- cards ------------------------------------------------------------------------
    def cards(self, view: RatView) -> list[Card]:
        """The RAT's team cards, by team, each with its scratches and grade."""
        by_card: dict[int, list[Row]] = {}
        for s in self.store.scratches(rat_id=view.id):
            by_card.setdefault(s["team_sheet_id"], []).append(s)
        out = [self._card(view, row, by_card.get(row["id"], [])) for row in self.store.team_sheets(view.id)]
        return sorted(out, key=lambda c: team_order(c.team))

    def card(self, view: RatView, row: Row) -> Card:
        return self._card(view, row, self.store.scratches(team_sheet_id=row["id"]))

    @staticmethod
    def _card(view: RatView, row: Row, scratches: list[Row]) -> Card:
        card = card_of(row)
        live: dict[int, list[str]] = {}
        for s in scratches:
            if s["void_at"] is None:
                live.setdefault(s["position"], []).append(s["letter"])
        grade = grade_card(view.rat, card, live)
        rows = []
        for q, g in zip(card.questions, grade.rows):
            win = card.winning(view.rat, q.position)
            rows.append({"n": q.position, "found": g.found, "point": g.first_right, "counts": g.counts,
                         "scratches": [{**s, "right": s["letter"] in win} for s in scratches
                                       if s["position"] == q.position]})
        return Card(row, card, scratches, grade, rows)

    def lookup(self, credential: str) -> Row | None:
        """The team sheet a link token or a typed code opens."""
        key = lookup_key(credential)
        return self.store.team_sheet_by_hash(key) if key else None

    # ---- the time ----------------------------------------------------------------------
    @classmethod
    def timer(cls, view: RatView) -> dict | None:
        """While the tRAT is open: seconds since it was opened (`elapsed`), the limit and
        the seconds left (None without a limit), and whether it closes by itself."""
        return cls.timer_of(view.row)

    @staticmethod
    def timer_of(row: Row) -> dict | None:
        """timer() from the RAT's row alone (the phones' polls don't parse the RAT)."""
        if row["trat_state"] != "open" or not row["trat_opened_at"]:
            return None
        elapsed = max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(row["trat_opened_at"]))
                             .total_seconds()))
        limit = row["trat_minutes"] * 60 if row["trat_minutes"] else None
        left = None if limit is None else max(0, limit - elapsed)
        return {"elapsed": elapsed, "limit": limit, "left": left,
                "autoclose": bool(row["trat_autoclose"] and limit)}

    def expire(self, view: RatView) -> bool:
        """Close the tRAT if its time is up and it closes by itself; True if it was closed now."""
        return self.expire_row(view.row)

    def expire_row(self, row: Row) -> bool:
        """expire() from the RAT's row alone."""
        t = self.timer_of(row)
        if t and t["autoclose"] and t["left"] == 0:
            return self.store.close_trat_by_itself(row["id"], row["trat_opened_at"])
        return False

    def close_if_all_done(self, view: RatView, cards: list[Card] | None = None) -> bool:
        """Close the tRAT if it closes when every team is done and every team is; True if
        it was closed now."""
        row = view.row
        if row["trat_state"] != "open" or not row["trat_close_when_done"]:
            return False
        cards = self.cards(view) if cards is None else cards
        if cards and all(k.done for k in cards):
            return self.store.close_trat_by_itself(row["id"], row["trat_opened_at"])
        return False

    def version(self, rat_row: Row, card_row: Row) -> str:
        """A short fingerprint of everything a phone's card shows (public()) except the
        seconds left: the tRAT's state and time settings, the staff's message, the card's
        scratches and voids, and the RAT itself (its scoring and title: every save raises its `revision`). A
        phone sends the version it has; if nothing changed, the answer is "same" and the
        card isn't built (scratch.py). It is read before the card is built, so a card is
        never older than its version."""
        parts = (card_row["id"], rat_row["trat_state"], rat_row["trat_opened_at"], rat_row["trat_minutes"],
                 rat_row["trat_autoclose"], rat_row["revision"], rat_row["trat_message"],
                 rat_row["trat_message_at"], self.store.scratch_counts(card_row["id"]))
        return hashlib.blake2s(repr(parts).encode(), digest_size=8).hexdigest()

    def left(self, rat_row: Row) -> dict:
        """The seconds left, as public() puts it in a card: only while open, with a limit."""
        t = self.timer_of(rat_row) if rat_row["trat_state"] == "open" else None
        return {"left": t["left"]} if t and t["limit"] is not None else {}

    def summary(self, view: RatView) -> dict:
        """For the RAT's page: whether it has a tRAT, its state, how many team sheets."""
        return {"has": view.row["has_trat"], "state": view.row["trat_state"],
                "cards": len(self.store.team_sheets(view.id)), "scratched": self.store.has_scratches(view.id)}

    def public(self, view: RatView, card: Card) -> dict:
        """The card as a phone sees it: per question its letters, what was scratched
        (and whether it was right), and how many scratches the server has (`seen`, to
        send back with the next scratch). No card unless the tRAT is open; never a
        letter's answer before it is scratched. `done`: every answer is found. `message`:
        the staff's line ({"text", "at"}), in every state, if there is one."""
        state = view.row["trat_state"] or "waiting"
        out = {"team": card.team, "title": view.rat.title, "state": state,
               "points": card.grade.points, "max": card.grade.max_points, "done": card.done}
        if view.row["trat_message"]:
            out["message"] = {"text": view.row["trat_message"], "at": view.row["trat_message_at"]}
        if state != "open":
            return out
        out.update(self.left(view.row))                     # seconds; the phone counts down from it
        questions = []
        for q, g in zip(card.card.questions, card.grade.rows):
            mine = [s for s in card.scratches if s["position"] == q.position]
            win = card.card.winning(view.rat, q.position)
            questions.append({
                "n": q.position, "letters": card.card.letters(q.position), "seen": len(mine),
                "scratched": [{"letter": s["letter"], "right": s["letter"] in win} for s in mine
                              if s["void_at"] is None],
                "found": g.found, "point": g.first_right, "counts": g.counts})
        out["questions"] = questions
        return out

    def scratch(self, view: RatView, card_row: Row, position: int, letter: str, seen: int,
                device: str | None = None) -> str:
        """A scratch from a phone. Returns Store.scratch's answer, or "invalid"."""
        card = card_of(card_row)
        if not 1 <= position <= len(card.questions) or letter not in card.letters(position):
            return "invalid"
        return self.store.scratch(card_row["id"], position, letter, card.winning(view.rat, position), seen,
                                  device=device)

    # ---- scores ------------------------------------------------------------------------
    def max_points(self, view: RatView) -> int:
        return sum(view.rat.questions[q].counts for q in view.rat.trat_questions)

    def student_scores(self, view: RatView, states: list[dict], cards: list[Card] | None = None) -> dict:
        """Student id -> {"points" (None: no score yet), "how", "team"} for every student
        with an iRAT sheet. A score is there once the tRAT is closed, or set by hand."""
        cards = self.cards(view) if cards is None else cards
        team_points = {c.team: c.grade.points for c in cards}
        hand = self.store.trat_scores(view.id)
        state, top = view.row["trat_state"], self.max_points(view)
        closed = state in ("closed", "cancelled")
        out = {}
        for st in states:
            sid, team = st["student"]["id"], st["student"]["team"]
            if sid in hand:
                points, how = hand[sid]["points"], f"set by hand: {hand[sid]['reason']}"
            elif state == "cancelled":
                points, how = None, "tRAT cancelled: the iRAT score"
                if st["status"] == "done":
                    points = _scaled(st["points"], st["max_points"], top)
            elif st["no_sheet"] and st["no_sheet"]["kind"] in ("absent", "zero"):
                points, how = 0, "no iRAT sheet: given 0"
            elif team in team_points:
                points, how = team_points[team], f"team {team}"
            else:
                points, how = None, "no team card"
            if not closed and sid not in hand:
                points = None
            out[sid] = {"points": points, "how": how, "team": team}
        return out


def _scaled(points: int, of: int, top: int) -> float | int:
    """iRAT points as tRAT points (the same when both have the same maximum)."""
    if of == top or not of:
        return points
    return round(points * top / of, 1)
