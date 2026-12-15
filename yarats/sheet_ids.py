"""Sheet IDs: 8 random Crockford base32 characters plus one check character.

Printed as  7K3F-9QX2-M  and encoded in the QR as  Y1:7K3F9QX2M  ("Y1" = version 1
of this ID format; it is not the sheet layout, which the answer key records).
Sheets built since 2026-12 have  Y2:7K3F9QX2M.<blob>: the same id, then the sheet's
answer key, encrypted (qrkey.py), for scoring sheets without the database. Everything
here reads both; `parse_qr` splits off the blob.
Crockford base32 avoids I, L, O and U, so a TA typing an ID by hand
can't confuse 1/I/L or 0/O, and the check character catches a mistyped one.
The ID is random: it carries no personal data.
"""
from __future__ import annotations

import secrets

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CHECK_ALPHABET = ALPHABET + "*~$=U"          # Crockford mod-37 check symbols
QR_PREFIX = "Y1:"
QR_PREFIX_KEY = "Y2:"                         # the id, ".", and the encrypted answer key


def _check(body: str) -> str:
    value = 0
    for ch in body:
        value = value * 32 + ALPHABET.index(ch)
    return CHECK_ALPHABET[value % 37]


def new_sheet_id() -> str:
    # Redraw until the check character is a letter or digit: the symbols * ~ $ =
    # are valid Crockford checks but awkward to print (LaTeX) and to read aloud.
    while True:
        body = "".join(secrets.choice(ALPHABET) for _ in range(8))
        check = _check(body)
        if check.isalnum():
            return body + check


def parse_qr(text: str) -> tuple[str, str | None]:
    """(sheet id as written, blob or None) from a QR's text: Y1:<id> or Y2:<id>.<blob>."""
    text = text.strip()
    if text.upper().startswith(QR_PREFIX_KEY) and "." in text:
        sid, blob = text[len(QR_PREFIX_KEY):].split(".", 1)
        return sid, blob
    return text, None


def normalise(s: str) -> str:
    """Accept what a person types or a QR contains: case, dashes, prefix, O->0, I/L->1.
    A Y2 QR's text gives its sheet id."""
    s = parse_qr(s)[0].upper()
    if s.startswith(QR_PREFIX):
        s = s[len(QR_PREFIX):]
    s = s.replace("-", "").replace(" ", "")
    return s.translate(str.maketrans("OIL", "011"))


def is_valid(s: str) -> bool:
    s = normalise(s)
    return (len(s) == 9 and all(c in ALPHABET for c in s[:8])
            and s[8] == _check(s[:8]))


def display(sheet_id: str) -> str:
    s = normalise(sheet_id)
    return f"{s[:4]}-{s[4:8]}-{s[8]}"


def qr_payload(sheet_id: str) -> str:
    return QR_PREFIX + normalise(sheet_id)
