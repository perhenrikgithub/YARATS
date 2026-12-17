"""The answer key inside a sheet's QR code (QR format "Y2"), for scoring sheets
without the database.

Every sheet's QR holds its sheet id, as before, and an encrypted record of what
is needed to score that sheet from the paper alone: the course, the RAT, the
student's login and, for each printed row, which question it is, its option order
and which options give the point. If the site and all its backups are lost, a
stack of filled-in sheets (or their scans) can still be turned into iRAT scores
with `recovery/recover.py` (recovery/README.md) and the recovery key (the keyring below). The tRAT
is not covered: teams scratch on phones, and that is only in the database.

    QR text   Y2:<sheet id>.<blob>              (Y1:<sheet id> before 2026-12)
    blob      base32 (A-Z 2-7, no padding) of  key number (1 byte) | nonce (12) | ciphertext + tag (16)

The record is encrypted with AES-GCM (256-bit key, a fresh random nonce per sheet),
the QR's "Y2:<sheet id>" and the key number as associated data, so a blob can't be
moved to another sheet and a student sees only noise: a RAT whose answer is always
A looks no different from one where it never is. The name is not in it (it is
printed on the sheet); the login is, since that is what Canvas matches on.

Everything in the QR text is in the QR code's alphanumeric set (0-9 A-Z and a few
signs), which packs 5.5 bits per character instead of 8, so the code is made here
(`qr_modules`, OpenCV's encoder, alphanumeric mode, error correction Q) and drawn by
LaTeX as squares; LaTeX's qrcode package knows only byte mode and is slow at this
size (1.3 s a sheet). With a login of up to 8 characters, 20 questions make a version
9 code (53 modules), 10 a version 8 (49): in the sheet's 20 mm box a module is
0.38-0.41 mm, 4.4-4.8 pixels at 300 dpi; a 20-character login makes 20 questions a
version 10 (57, 0.35 mm). All of them read from simulated 200 and 300 dpi scans
(scan.read.qr_text takes a second, sharper look when the first fails).

The record, packed (byte fields first, then the rows as bits):

    version 1 | layout 1 | len+code | len+semester | RAT number 1 (0 none)
    | date 2 (days since 2020-01-01, 0 none) | len+login | rows 1
    then per printed row, 20 bits: question (its place in the RAT's iRAT, 0-based) 5
    | options - 2 (2) | option order (rank of the permutation printed letter -> option
    as written) 7 | options that give the point (bit i = option i as written) 5 | counts 1

The keyring (data/qr_keys.json) is its own file, not derived from the session key:
new sheets use its newest key, older keys stay to read older sheets. Keep a copy
off the server (site admins download it as the recovery key, /admin/recovery-key);
without it the blobs can't be read. `yarats-web qr-key --rotate` adds a key.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path

VERSION = 1
PREFIX = "Y2:"
KEYRING = "qr_keys.json"
KEYRING_FORMAT = "yarats/qr-keys-v1"
EPOCH = date(2020, 1, 1)
MAX_OPTIONS = 5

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


# ---- the keyring --------------------------------------------------------------------
@dataclass
class Keyring:
    keys: dict[int, bytes]          # key number -> 32-byte AES key

    @property
    def newest(self) -> int:
        return max(self.keys)

    def to_dict(self) -> dict:
        return {"format": KEYRING_FORMAT,
                "about": "YARATS recovery key: reads the answer keys in the iRAT sheets' QR codes "
                         "(python recovery/recover.py --keys this-file scans/, see recovery/README.md). "
                         "Keep it secret and safe.",
                "keys": [{"id": k, "key": base64.b64encode(v).decode(), "created": self._created.get(k, "")}
                         for k, v in sorted(self.keys.items())]}

    def __post_init__(self):
        self._created: dict[int, str] = {}

    @classmethod
    def from_dict(cls, d: dict) -> Keyring:
        if d.get("format") != KEYRING_FORMAT:
            raise QrKeyError(f"not a YARATS recovery key (format {d.get('format')!r})")
        ring = cls({int(k["id"]): base64.b64decode(k["key"]) for k in d["keys"]})
        ring._created = {int(k["id"]): k.get("created", "") for k in d["keys"]}
        if not ring.keys or any(len(v) != 32 or not 0 < k < 256 for k, v in ring.keys.items()):
            raise QrKeyError("the recovery key file is damaged")
        return ring

    @classmethod
    def load(cls, path: str | Path) -> Keyring:
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise QrKeyError(f"{path}: {e}") from e

    def save(self, path: str | Path) -> None:
        """Write atomically, readable by the owner only."""
        path = Path(path)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, path)

    def created(self, number: int) -> str:
        """When key `number` was made (UTC, ISO), or "" if the file doesn't say."""
        return self._created.get(number, "")

    def add_key(self) -> int:
        """A new key, used for every sheet built from now on; returns its number."""
        number = max(self.keys, default=0) + 1
        if number > 255:
            raise QrKeyError("the keyring is full (255 keys)")
        self.keys[number] = secrets.token_bytes(32)
        self._created[number] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return number


def keyring(data: Path) -> Keyring:
    """The data folder's keyring; made (with one key) the first time."""
    path = data / KEYRING
    if path.is_file():
        return Keyring.load(path)
    ring = Keyring({})
    ring.add_key()
    ring.save(path)
    return ring


# ---- the QR text --------------------------------------------------------------------
def _aad(sheet_id: str, number: int) -> bytes:
    return f"{PREFIX}{sheet_id}".encode() + bytes([number])


def seal(rec: Record, sheet_id: str, ring: Keyring) -> str:
    """The blob for a sheet (with the keyring's newest key)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    number = ring.newest
    nonce = secrets.token_bytes(12)
    box = AESGCM(ring.keys[number]).encrypt(nonce, pack(rec), _aad(sheet_id, number))
    return base64.b32encode(bytes([number]) + nonce + box).decode().rstrip("=")


def open_blob(blob: str, sheet_id: str, ring: Keyring) -> Record:
    """The record in a sheet's blob; QrKeyError if it can't be read with this keyring."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        raw = base64.b32decode(blob + "=" * (-len(blob) % 8))
    except ValueError as e:
        raise QrKeyError("the QR's key part is damaged") from e
    if len(raw) < 1 + 12 + 16:
        raise QrKeyError("the QR's key part is too short")
    number = raw[0]
    if number not in ring.keys:
        raise QrKeyError(f"the sheet was printed with key {number}, which this recovery key doesn't have")
    try:
        plain = AESGCM(ring.keys[number]).decrypt(raw[1:13], raw[13:], _aad(sheet_id, number))
    except InvalidTag:
        raise QrKeyError("the QR's key part doesn't match this recovery key (or the sheet id)") from None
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
