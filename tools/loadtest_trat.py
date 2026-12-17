"""Load test for the tRAT: many simulated phones open their team's scratchcard almost at
once, poll it as scratch.js does, scratch, and race each other (docs/deploy.md, Load tests).

Fictional data only. On a scratch course:

    python tools/loadtest_trat.py roster --teams 150 -o loadtest_groups.csv
        upload it under Students, write or import a short RAT with a tRAT, build and
        download the sheets PDF, open the tRAT (no time limit), then:
    python tools/loadtest_trat.py run --url https://rats.example.no --pdf sheets.pdf

`run` reads each team's code from the team sheets in the PDF (the short code under
the QR code) and starts one phone per team within `--ramp` seconds. Each phone loads
the page and its static files (a first visit, nothing cached), then fetches the card
every `--poll` s with its version, as scratch.js does, and scratches every `--every` s
until its card is done. At `--burst` s every phone scratches at the same moment; with
`--pairs N`, N teams have a second phone that scratches the same question with another
letter at that moment (one of the two must lose: "stale" or "found"); `--watchers N`
gives every team N more phones that only fetch the card, as teammates' phones do (in
class most requests are those). At the end it
checks every team's card against the scratches the phones were told were accepted, and
prints the times per kind of request. NFR7: a scratch answered in under 0.5 s with all
teams scratching.

Needs httpx and pypdfium2 (both in the project's dependencies); h2 for HTTP/2, which
phones use with Caddy, if installed. On macOS raise the open files limit first:
`ulimit -n 4096`.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import random
import re
import ssl
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

CODE = re.compile(r"\b([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z])\b")
TEAM_SHEET = "answer together"                  # on every team sheet with a QR code (yarats-trat.sty)
ASSET = re.compile(r"""(?:src|href)="(/static/[^"]+)\"""")


# ---- the roster -----------------------------------------------------------------------
def roster(teams: int, per_team: int, out: Path) -> None:
    """A Canvas group export (docs/canvas.md) with fictional students: `teams` teams of
    `per_team` students each."""
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(["name", "canvas_user_id", "login_id", "sections", "group_name", "canvas_group_id"])
        n = 0
        for t in range(1, teams + 1):
            for _ in range(per_team):
                n += 1
                w.writerow([f"Test, Phone {n:03d}", 100000 + n, f"phone{n:03d}@example.no", "LOADTEST",
                            f"Team {t}", 90000 + t])
    print(f"{out}: {n} students in {teams} teams")


def codes_in(pdf: Path) -> list[str]:
    """The team codes printed on the team sheets of a built sheets PDF."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        found = []
        for page in doc:
            text = page.get_textpage().get_text_range()
            if TEAM_SHEET in text and (m := CODE.search(text)):
                found.append(m.group(1))
        return list(dict.fromkeys(found))
    finally:
        doc.close()


# ---- measuring ------------------------------------------------------------------------
@dataclass
class Log:
    t0: float
    rows: list = field(default_factory=list)      # (seconds since start, kind, status, ms, result)
    accepted: dict = field(default_factory=lambda: defaultdict(int))   # (code, question) -> scratches

    async def call(self, kind: str, request) -> tuple[int, object]:
        start = time.perf_counter()
        try:
            r = await request
            status, body = r.status_code, r
        except Exception as e:  # noqa: BLE001  (any failure is a failed request, kept with its kind)
            status, body = 0, e
        ms = (time.perf_counter() - start) * 1000
        self.rows.append((start - self.t0, kind, status, ms, ""))
        return status, body


@dataclass
class Settings:
    url: str
    poll: float
    every: tuple[float, float]
    burst: float
    duration: float
    ramp: float
    http2: bool


def _open(card: dict) -> list[dict]:
    return [q for q in card.get("questions", []) if not q["found"]]


def _letter(q: dict, avoid: str = "") -> str | None:
    tried = {s["letter"] for s in q["scratched"]} | {avoid}
    left = [x for x in q["letters"] if x not in tried]
    return random.choice(left) if left else None


async def phone(code: str, s: Settings, log: Log, tls: ssl.SSLContext, racer: bool = False,
                partner: dict | None = None) -> dict:
    """One phone on one team. Returns its last card. A racer only scratches at the burst,
    the same question as its partner phone (shared through `partner`), another letter; a
    racer without a partner (a watcher: a teammate's phone) never scratches."""
    import httpx
    base = f"/t/{code.replace('-', '')}"
    await asyncio.sleep(random.uniform(0, s.ramp))
    # One TLS context for all phones: making one per client costs ~0.1 s of the event loop each,
    # which would hold up every other phone while they connect.
    async with httpx.AsyncClient(base_url=s.url, http2=s.http2, timeout=30, verify=tls) as c:
        status, r = await log.call("page", c.get(base))
        if status != 200:
            return {}
        for path in sorted(set(ASSET.findall(r.text))):
            await log.call("static", c.get(path))
        status, r = await log.call("card", c.get(base + "/card"))
        card = r.json() if status == 200 else {}

        async def scratch(kind: str, q: dict, letter: str) -> None:
            nonlocal card
            body = {"question": q["n"], "letter": letter, "seen": q["seen"]}
            status, r = await log.call(kind, c.post(base + "/scratch", json=body))
            if status == 200:
                out = r.json()
                log.rows[-1] = log.rows[-1][:4] + (out["result"],)
                if out["result"] in ("right", "wrong"):
                    log.accepted[(code, q["n"])] += 1
                card = out["card"]

        end = log.t0 + s.duration
        burst_at = log.t0 + s.burst
        next_poll = time.perf_counter() + s.poll
        next_scratch = time.perf_counter() + (float("inf") if racer else random.uniform(*s.every))
        burst_done = False
        while time.perf_counter() < end:
            now = time.perf_counter()
            if not burst_done and now >= burst_at:
                burst_done = True
                if racer:                                     # the partner's question, as it saw it
                    await asyncio.sleep(0.05)
                    q = partner.get("q") if partner else None
                    letter = q and _letter(q, partner.get("letter", ""))
                else:
                    q = (_open(card) or [None])[0]
                    letter = q and _letter(q)
                    if partner is not None and q:
                        partner.update(q=q, letter=letter)
                        await asyncio.sleep(0.05)
                if q and letter:
                    await scratch("scratch-race" if racer else "scratch-burst", q, letter)
                continue
            if now >= next_scratch:
                q = (_open(card) or [None])[0]
                if q and (letter := _letter(q)):
                    await scratch("scratch", q, letter)
                next_scratch = time.perf_counter() + random.uniform(*s.every)
                continue
            if now >= next_poll:                             # as scratch.js: with the card's version
                status, r = await log.call("card", c.get(base + "/card", params={"v": card.get("v", "")}))
                if status == 200 and not (out := r.json()).get("same"):
                    card = out
                next_poll = time.perf_counter() + s.poll
                continue
            wake = min(next_poll, next_scratch, end if burst_done else burst_at, end)
            await asyncio.sleep(max(0.0, wake - time.perf_counter()))
        status, r = await log.call("card", c.get(base + "/card"))
        return r.json() if status == 200 else card


async def run(codes: list[str], s: Settings, pairs: int, watchers: int = 0) -> Log:
    import certifi

    tls = ssl.create_default_context(cafile=certifi.where())   # httpx's own CA bundle
    log = Log(t0=time.perf_counter() + 1.0)
    await asyncio.sleep(1.0)
    tasks, teams = [], []
    for i, code in enumerate(codes):
        partner = {} if i < pairs else None
        tasks.append(phone(code, s, log, tls, partner=partner))
        teams.append(code)
        if partner is not None:
            tasks.append(phone(code, s, log, tls, racer=True, partner=partner))
            teams.append(code)
        for _ in range(watchers):
            tasks.append(phone(code, s, log, tls, racer=True))
            teams.append(code)
    log.phones = len(tasks)
    cards = await asyncio.gather(*tasks)
    log.final = {}
    for code, card in zip(teams, cards):
        if card:
            log.final[code] = card
    return log


# ---- the report -----------------------------------------------------------------------
def report(log: Log, s: Settings, phones: int, pairs: int) -> int:
    print(f"\n{phones} phones, {len(log.rows)} requests in {s.duration:.0f} s "
          f"({len(log.rows) / s.duration:.0f} a second); times in ms\n")
    print(f"{'':16}{'count':>7}{'failed':>8}{'median':>8}{'p95':>8}{'most':>8}")
    worst = 0
    for kind in ("page", "static", "card", "scratch", "scratch-burst", "scratch-race"):
        rows = [r for r in log.rows if r[1] == kind]
        if not rows:
            continue
        ms = sorted(r[3] for r in rows)
        bad = sum(1 for r in rows if not 200 <= r[2] < 300)
        worst += bad
        p95 = ms[min(len(ms) - 1, int(0.95 * len(ms)))]
        print(f"{kind:16}{len(rows):7}{bad:8}{statistics.median(ms):8.0f}{p95:8.0f}{ms[-1]:8.0f}")
    statuses = Counter(r[2] for r in log.rows if not 200 <= r[2] < 300)
    if statuses:
        print("\nfailed, by status (0: no answer):", dict(statuses))
    results = Counter(r[4] for r in log.rows if r[1].startswith("scratch"))
    print("scratch results:", dict(results))
    races = sum(1 for r in log.rows if r[1] == "scratch-race")
    if pairs:
        lost = sum(1 for r in log.rows
                   if r[1] in ("scratch-burst", "scratch-race") and r[4] in ("stale", "found"))
        print(f"races at the burst: {races} (of {pairs} pairs), lost: {lost} (expected: {races})")

    # Every scratch a phone was told was accepted is on the card, and nothing else is.
    wrong = []
    for code, card in log.final.items():
        for q in card.get("questions", []):
            if q["seen"] != log.accepted.get((code, q["n"]), 0):
                told = log.accepted.get((code, q["n"]), 0)
                wrong.append(f"{code} q{q['n']}: {q['seen']} scratches on the card, {told} accepted")
            letters = [x["letter"] for x in q["scratched"]]
            if len(letters) != len(set(letters)):
                wrong.append(f"{code} q{q['n']}: a letter scratched twice {letters}")
    done = sum(1 for c in log.final.values() if c.get("questions") and not _open(c))
    print(f"cards finished: {done} of {len(log.final)}")
    print("consistency: " + ("OK" if not wrong else f"{len(wrong)} problems:\n  " + "\n  ".join(wrong[:20])))
    slow = [r for r in log.rows if r[1].startswith("scratch") and r[3] >= 500]
    print(f"scratches at 0.5 s or more: {len(slow)}" + ("  (NFR7 not met)" if slow else "  (NFR7 met)"))
    return 1 if worst or wrong or slow else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("roster", help="write a fictional Canvas group export")
    r.add_argument("--teams", type=int, default=150)
    r.add_argument("--per-team", type=int, default=1)
    r.add_argument("-o", "--out", type=Path, default=Path("loadtest_groups.csv"))
    g = sub.add_parser("run", help="the load test")
    g.add_argument("--url", required=True, help="the site, e.g. https://rats.example.no")
    src = g.add_mutually_exclusive_group(required=True)
    src.add_argument("--pdf", type=Path, help="the RAT's sheets PDF (the team codes)")
    src.add_argument("--codes", type=Path, help="or a text file with one team code per line")
    g.add_argument("--teams", type=int, help="use only the first N teams")
    g.add_argument("--pairs", type=int, default=10, help="teams with a second phone racing at the burst")
    g.add_argument("--watchers", type=int, default=0,
                   help="more phones per team that only fetch the card (teammates' phones)")
    g.add_argument("--ramp", type=float, default=2.0, help="phones open their card within this many s")
    g.add_argument("--poll", type=float, default=3.0, help="s between card fetches (scratch.js: 3)")
    g.add_argument("--every", type=float, nargs=2, default=(4.0, 10.0),
                   help="s between a phone's scratches (from, to)")
    g.add_argument("--burst", type=float, default=20.0, help="s after the start: all scratch at once")
    g.add_argument("--duration", type=float, default=240.0, help="s the test runs")
    g.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    if a.cmd == "roster":
        roster(a.teams, a.per_team, a.out)
        return 0
    random.seed(a.seed)
    codes = (codes_in(a.pdf) if a.pdf else a.codes.read_text().split())[: a.teams]
    if not codes:
        print(f"No team codes in {a.pdf or a.codes}: the sheets PDF of a RAT with a tRAT?", file=sys.stderr)
        return 2
    try:
        import h2  # noqa: F401
        http2 = True
    except ImportError:
        http2 = False
    s = Settings(a.url.rstrip("/"), a.poll, tuple(a.every), a.burst, a.duration, a.ramp, http2)
    pairs = min(a.pairs, len(codes))
    phones = len(codes) * (1 + a.watchers) + pairs
    print(f"{len(codes)} teams, {phones} phones, HTTP/{'2' if http2 else '1.1'}, "
          f"{a.duration:.0f} s; the burst at {a.burst:.0f} s")
    log = asyncio.run(run(codes, s, pairs, a.watchers))
    return report(log, s, log.phones, pairs)


if __name__ == "__main__":
    sys.exit(main())
