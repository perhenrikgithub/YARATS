"""The answer key inside a sheet's QR code (QR format "Y2"), for scoring sheets
without the database.

Every sheet's QR holds its sheet id, as before, and an encrypted record of what
is needed to score that sheet from the paper alone: the course, the RAT, the
student's login and, for each printed row, which question it is, its option order
and which options give the point. If the site and all its backups are lost, a
stack of filled-in sheets (or their scans) can still be turned into iRAT scores
with `recovery/recover.py` (recovery/README.md), and nothing else. The tRAT is not
covered: teams scratch on phones, and that is only in the database.

    QR text   Y2:<sheet id>.<blob>              (Y1:<sheet id> before 2026-12)
    blob      base32 (A-Z 2-7, no padding) of   0 (1 byte) | ciphertext | tag (8)
              (sheets built 2026-12-15 to -17:  key number 1.. | nonce (12) | ciphertext + tag)

The record is "encrypted" with AES-GCM under PUBLIC_KEY, a key that is in this file
for anyone to read: it hides the answers from a glance, a phone's camera and an
online base32 decoder, not from someone who finds this code. That was decided
(2026-12-17) over a secret per-site key: a secret key that is lost loses the
recovery it exists for, and a student who could get through all this during the
test with the phone in the bag could as well photograph the questions. If that
changes, a key number other than 0 is a secret key again (`Keyring`). The nonce is
derived from the sheet id and the tag cut to 8 bytes (secrecy doesn't matter, and the
20 bytes saved make the code a version smaller); the QR's "Y2:<sheet id>" and the key
number are associated data, so the tag checks that the blob was read whole and
belongs to this sheet. The name is not in it (it is printed
on the sheet); the login is, since that is what Canvas matches on.

Everything in the QR text is in the QR code's alphanumeric set (0-9 A-Z and a few
signs), which packs 5.5 bits per character instead of 8, so the code is made here
(`qr_modules`, OpenCV's encoder, alphanumeric mode, error correction Q) and drawn by
LaTeX as squares; LaTeX's qrcode package knows only byte mode and is slow at this
size (1.3 s a sheet). QR_SIZES below is pinned by a test.

The record, packed (byte fields first, then the rows as bits):

    version 1 | layout 1 | len+code | len+semester | RAT number 1 (0 none)
    | date 2 (days since 2020-01-01, 0 none) | len+login | rows 1
    then per printed row, 20 bits: question (its place in the RAT's iRAT, 0-based) 5
    | options - 2 (2) | option order (rank of the permutation printed letter -> option
    as written) 7 | options that give the point (bit i = option i as written) 5 | counts 1

Sheets built from 2026-12-15 to 2026-12-17 used a secret per-site key, from
data/qr_keys.json (`Keyring`, format yarats/qr-keys-v1): recover.py reads those with
--keys and that file (it stays in the backups if a site has it). Nothing makes one now.
"""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import permutations
from pathlib import Path

VERSION = 1
PREFIX = "Y2:"
KEYRING = "qr_keys.json"
KEYRING_FORMAT = "yarats/qr-keys-v1"
EPOCH = date(2020, 1, 1)
MAX_OPTIONS = 5
# PUBLIC: in the repository for anyone to read, on purpose (see the top). Never change it:
# sheets already printed are read with it.
PUBLIC_KEY = hashlib.sha256(b"YARATS QR answer key: public, it obscures, it doesn't protect").digest()
PUBLIC = 0                     # the key number of PUBLIC_KEY; 1.. are a site's own keys (Keyring)

# QR version and its modules per side in the 20 mm box, with a login of up to 8 characters
QR_SIZES = {10: (7, 45), 20: (8, 49)}
TAG = 8                        # bytes of the GCM tag kept under the public key

# permutations of range(n), in a fixed order: index = the rank stored in 7 bits
_PERMS = {n: list(permutations(range(n))) for n in range(1, MAX_OPTIONS + 1)}


class QrKeyError(ValueError):
    """A blob that can't be read: no key for it, tampered with, or not a record."""


# ---- the record ---------------------------------------------------------------------
@dataclass(frozen=True)
class Row:
    question: int            # 0-based place of the question in the RAT's iRAT list
    order: tuple[int, ...]   # printed letter i shows option order[i] (as written: 0 = A in the editor)
    points: frozenset[int]   # options (as written) that give the point
    counts: bool = True      # False: the question doesn't count

    def option_of(self, letter_index: int) -> int:
        return self.order[letter_index]


@dataclass(frozen=True)
class Record:
    layout: str              # "v2", ...
    course_code: str
    semester: str
    rat_number: int | None
    rat_date: str | None     # ISO date
    login: str
    rows: tuple[Row, ...]

    @property
    def option_counts(self) -> list[int]:
        return [len(r.order) for r in self.rows]


def _short(text: str, what: str) -> bytes:
    raw = text.encode("utf-8")
    if len(raw) > 255:
        raise ValueError(f"{what} is too long for the QR ({len(raw)} bytes)")
    return bytes([len(raw)]) + raw


def pack(rec: Record) -> bytes:
    out = bytearray([VERSION, int(rec.layout.lstrip("v"))])
    out += _short(rec.course_code, "course code") + _short(rec.semester, "semester")
    number = rec.rat_number or 0
    out.append(number if number <= 255 else 0)
    days = 0
    if rec.rat_date:
        try:
            days = (date.fromisoformat(rec.rat_date[:10]) - EPOCH).days + 1
        except ValueError:
            days = 0
    out += (days if 0 < days < 65536 else 0).to_bytes(2, "big")
    out += _short(rec.login, "login")
    out.append(len(rec.rows))
    bits = 0
    for r in rec.rows:
        n = len(r.order)
        if not 2 <= n <= MAX_OPTIONS or not 0 <= r.question < 32:
            raise ValueError("a row the QR can't hold")
        mask = sum(1 << i for i in r.points)
        bits = (bits << 20) | (r.question << 15) | ((n - 2) << 13) | (_PERMS[n].index(tuple(r.order)) << 6) \
            | (mask << 1) | int(r.counts)
    nbits = 20 * len(rec.rows)
    pad = -nbits % 8
    out += (bits << pad).to_bytes((nbits + pad) // 8, "big")
    return bytes(out)


def unpack(raw: bytes) -> Record:
    try:
        if raw[0] != VERSION:
            raise QrKeyError(f"record version {raw[0]} (this version reads {VERSION})")
        i = 2

        def short() -> str:
            nonlocal i
            n = raw[i]
            s = raw[i + 1:i + 1 + n].decode("utf-8")
            i += 1 + n
            return s
        layout = f"v{raw[1]}"
        code, semester = short(), short()
        number = raw[i] or None
        days = int.from_bytes(raw[i + 1:i + 3], "big")
        i += 3
        login = short()
        nrows = raw[i]
        i += 1
        nbits = 20 * nrows
        body = raw[i:i + (nbits + 7) // 8]
        if len(body) != (nbits + 7) // 8:
            raise QrKeyError("record cut short")
        bits = int.from_bytes(body, "big") >> (-nbits % 8)
        rows = []
        for k in range(nrows):
            v = (bits >> (20 * (nrows - 1 - k))) & 0xFFFFF
            n = ((v >> 13) & 3) + 2
            rank = (v >> 6) & 0x7F
            if rank >= len(_PERMS[n]):
                raise QrKeyError("record has an option order that can't be")
            mask = (v >> 1) & 0x1F
            points = frozenset(b for b in range(MAX_OPTIONS) if mask >> b & 1)
            rows.append(Row(v >> 15, _PERMS[n][rank], points, bool(v & 1)))
    except (IndexError, UnicodeDecodeError) as e:
        raise QrKeyError("not a sheet record") from e
    when = (EPOCH + timedelta(days=days - 1)).isoformat() if days else None
    return Record(layout, code, semester, number, when, login, tuple(rows))


# ---- the old per-site keys ------------------------------------------------------------
@dataclass
class Keyring:
    """A site's own keys, used for sheets built 2026-12-15 to -17 (data/qr_keys.json)."""
    keys: dict[int, bytes]          # key number -> 32-byte AES key

    def to_dict(self) -> dict:
        return {"format": KEYRING_FORMAT,
                "keys": [{"id": k, "key": base64.b64encode(v).decode()}
                         for k, v in sorted(self.keys.items())]}

    @classmethod
    def from_dict(cls, d: dict) -> Keyring:
        if d.get("format") != KEYRING_FORMAT:
            raise QrKeyError(f"not a YARATS recovery key (format {d.get('format')!r})")
        ring = cls({int(k["id"]): base64.b64decode(k["key"]) for k in d["keys"]})
        if not ring.keys or any(len(v) != 32 or not 0 < k < 256 for k, v in ring.keys.items()):
            raise QrKeyError("the recovery key file is damaged")
        return ring

    @classmethod
    def load(cls, path: str | Path) -> Keyring:
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise QrKeyError(f"{path}: {e}") from e


# ---- the QR text --------------------------------------------------------------------
def _aad(sheet_id: str, number: int) -> bytes:
    return f"{PREFIX}{sheet_id}".encode() + bytes([number])


def _nonce(sheet_id: str) -> bytes:
    return hashlib.sha256(b"YARATS QR nonce " + sheet_id.encode()).digest()[:12]


def seal(rec: Record, sheet_id: str) -> str:
    """The blob for a sheet, under the public key."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    enc = Cipher(algorithms.AES(PUBLIC_KEY), modes.GCM(_nonce(sheet_id))).encryptor()
    enc.authenticate_additional_data(_aad(sheet_id, PUBLIC))
    box = enc.update(pack(rec)) + enc.finalize()
    return base64.b32encode(bytes([PUBLIC]) + box + enc.tag[:TAG]).decode().rstrip("=")


def _open_public(raw: bytes, sheet_id: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if len(raw) < 1 + TAG:
        raise QrKeyError("the QR's key part is too short")
    box, tag = raw[1:-TAG], raw[-TAG:]
    dec = Cipher(algorithms.AES(PUBLIC_KEY), modes.GCM(_nonce(sheet_id), tag, min_tag_length=TAG)).decryptor()
    dec.authenticate_additional_data(_aad(sheet_id, PUBLIC))
    try:
        return dec.update(box) + dec.finalize()
    except InvalidTag:
        raise QrKeyError("the QR's key part doesn't match the sheet (misread, or another sheet's)") from None


def open_blob(blob: str, sheet_id: str, ring: Keyring | None = None) -> Record:
    """The record in a sheet's blob; QrKeyError if it can't be read. `ring` only for sheets
    built with a site's own key (2026-12-15 to -17)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        raw = base64.b32decode(blob + "=" * (-len(blob) % 8))
    except ValueError as e:
        raise QrKeyError("the QR's key part is damaged") from e
    number = raw[0] if raw else PUBLIC
    if number == PUBLIC:
        return unpack(_open_public(raw, sheet_id))
    if ring is None or number not in ring.keys:
        raise QrKeyError(f"printed in December 2026 with the site's own key {number}: it needs the site's "
                         "old qr_keys.json (recover.py --keys)")
    if len(raw) < 1 + 12 + 16:
        raise QrKeyError("the QR's key part is too short")
    try:
        plain = AESGCM(ring.keys[number]).decrypt(raw[1:13], raw[13:], _aad(sheet_id, number))
    except InvalidTag:
        raise QrKeyError("the QR's key part doesn't match the sheet (misread, or another sheet's)") from None
    return unpack(plain)


def qr_text(sheet_id: str, blob: str) -> str:
    return f"{PREFIX}{sheet_id}.{blob}"


def qr_modules(text: str) -> list[str]:
    """The QR code for `text` (alphanumeric mode, error correction Q), without its
    quiet zone: one string per row, "1" for a dark module."""
    import cv2
    params = cv2.QRCodeEncoder_Params()
    params.mode = cv2.QRCODE_ENCODER_MODE_ALPHANUMERIC
    params.correction_level = cv2.QRCODE_ENCODER_CORRECT_LEVEL_Q
    img = cv2.QRCodeEncoder.create(params).encode(text)
    q = 2                                            # OpenCV adds a quiet zone of 2 modules
    return ["".join("1" if v < 128 else "0" for v in row[q:-q]) for row in img[q:-q]]


def tikz_path(modules: list[str]) -> str:
    """The dark modules as one TikZ path of rectangles, 1 unit per module, y down
    (runs of a row merged; each reaches a little into the next row, so a screen's
    smoothing shows no hairline between rows): for yarats-irat.sty's `qrpath`."""
    parts = []
    for y, row in enumerate(modules):
        x = 0
        while x < len(row):
            if row[x] == "1":
                end = row.index("0", x) if "0" in row[x:] else len(row)
                parts.append(f"({x},{y})rectangle({end},{y + 1.05:g})")
                x = end
            else:
                x += 1
    return "".join(parts)


# ---- from a planned sheet -------------------------------------------------------------
def record_for(rat, sheet, layout: str, course_code: str, semester: str, number: int | None) -> Record:
    """The record of a planned sheet (key.KeySheet) of `rat` (ratfile.Rat). The login is the
    student's `student_no` (the site puts the login there)."""
    place = {qid: i for i, qid in enumerate(rat.irat_questions)}
    rows = []
    for q in sheet.questions:
        question = rat.questions[q.question_id]
        ids = [o.id for o in question.options]
        rows.append(Row(place[q.question_id], tuple(ids.index(o) for o in q.options),
                        frozenset(ids.index(o) for o in question.points_for if o in ids), question.counts))
    login = sheet.student.student_no or ""
    return Record(layout, course_code, semester, number, rat.date, login, tuple(rows))
