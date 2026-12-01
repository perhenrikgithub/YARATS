"""Make the demo site (demo/DEMO_README.md tells the story and how to run it).

    python -m demo.make_demo [out/demo] [--url http://<address>:8001]

Three courses (one archived, from last year), six accounts, RATs at every stage, from
a draft with problems to a closed RAT with final scores. The sheets are built with
pdflatex, filled in and "scanned" like paper (tests/scan_sim.py) and read by the site's
own reader, so flagged rows, crops and the review screen are real. Takes a few minutes.

--url is where phones reach the site: the QR codes on RAT 3's team sheets link there
(default: this computer's address on the network, port 8001).
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

from tests import scan_sim as sim
from yarats.ratfile import Student
from yarats.web.__main__ import lan_address
from yarats.web.app import create_app
from yarats.web.auth import hash_password
from yarats.web.mdfiles import Bundle, import_one
from yarats.web.trat import card_of

HERE = Path(__file__).resolve().parent
RATS = HERE / "rats"
PASSWORD = "demo-yarats-2026"

PEOPLE = {   # key: (e-mail, name, site admin)
    "sigrid": ("sigrid@example.org", "Sigrid Solheim", True),
    "lars": ("lars@example.org", "Lars Lund", False),
    "anna": ("anna@example.org", "Anna Aasen", False),
    "tor": ("tor@example.org", "Tor Tangen", False),
    "tina": ("tina@example.org", "Tina Tveit", False),
    "frida": ("frida@example.org", "Frida Fjeld", False),
}
FIRST = ["Ane", "Jonas", "Ingrid", "Sindre", "Thea", "Eirik", "Nora", "Mathias", "Sofie", "Henrik", "Emma",
         "Magnus", "Ida", "Kristian", "Maja", "Ola", "Sara", "Tobias", "Live", "Even", "Hedda", "Aksel",
         "Amir", "Leah", "Oskar", "Mina", "Jakob", "Selma", "Noah", "Iben"]
LAST = ["Holm", "Solberg", "Næss", "Vik", "Moen", "Berg", "Haugen", "Dahl", "Lie", "Strand", "Bakke",
        "Ås", "Lunde", "Eide", "Nygård", "Aasen", "Øien", "Rønning", "Sæther", "Tangen", "Engen", "Karlsen"]


def say(text: str) -> None:
    print(text, flush=True)


class Demo:
    def __init__(self, data: Path, url: str, seed: int = 7):
        self.app = create_app(data)
        self.c = self.app.state.yarats
        self.url = url.rstrip("/")
        self.rng = np.random.default_rng(seed)
        self.random = random.Random(seed)
        self.u: dict[str, int] = {}

    # ---- people and courses ------------------------------------------------------------
    def people(self) -> None:
        for key, (email, name, site) in PEOPLE.items():
            self.u[key] = self.c.store.add_user(email, name, hash_password(PASSWORD), site_admin=site)

    def course(self, cid: str, code: str, semester: str, name: str, icon: str, staff: dict[str, str],
               students: int, teams: int) -> list[Student]:
        s = self.c.store
        s.add_course(cid, code, semester, name, icon=icon, user=self.u["sigrid"])
        for key, role in staff.items():
            s.set_role(cid, self.u[key], role, by=self.u["sigrid"])
        names: set[str] = set()
        roster = []
        while len(roster) < students:
            name = f"{self.random.choice(FIRST)} {self.random.choice(LAST)}"
            if name in names:
                continue
            names.add(name)
            k = len(roster)
            roster.append(Student(f"{cid}-s{k + 1:02d}", name, name.split()[0].lower() + str(k + 1),
                                  str(k % teams + 1)))
        admin = next(k for k, r in staff.items() if r == "admin")
        s.save_students(cid, roster, user=self.u[admin])
        return roster

    # ---- RATs ---------------------------------------------------------------------------
    def rat(self, cid: str, file: str, by: str, date: str | None = None) -> str:
        """Import a .md (or a .zip with its images) as a draft, as the course page does."""
        path = RATS / file
        if path.suffix == ".zip":
            with zipfile.ZipFile(path) as z:
                files = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
            bundle = Bundle(path.name, files)
        else:
            bundle = Bundle("", {path.name: path.read_bytes()})
        md = bundle.markdown()[0]
        if date:
            text = bundle.files[md].decode()
            bundle.files[md] = re.sub(r"^date:.*$", f"date: {date}", text, count=1, flags=re.M).encode()
        res = import_one(self.c, self.c.store.course(cid), self.c.store.user(self.u[by]), bundle, md)
        if res.error:
            raise SystemExit(f"{file}: {res.error}")
        return res.rat_id

    def build(self, rat_id: str, by: str, downloaded_by: str | None = None) -> int:
        b = self.c.builds.start(rat_id, self.u[by], base_url=self.url)
        if self.c.builds.wait(b, timeout=300) != "done":
            raise SystemExit(f"building {rat_id} failed: {self.c.store.build(b)['error']}")
        if downloaded_by:
            self.c.store.add_download(b, self.u[downloaded_by])
        return b

    def trat(self, rat_id: str, by: str, skill: float = 0.65, end: str = "closed",
             upto: int | None = None) -> None:
        """Open the tRAT, let every team scratch (the first scratch right with `skill`), then
        close or cancel it. `upto`: teams stop after that many questions (cancelled midway)."""
        s = self.c.store
        s.set_trat_state(rat_id, "open", self.u[by])
        view = self.c.rats.get(rat_id, with_key=False)
        for row in s.team_sheets(rat_id):
            card = card_of(row)
            phone = f"demo-phone-team{row['team']}"
            for q in card.questions[:upto]:
                letters = list(card.letters(q.position))
                win = card.winning(view.rat, q.position)
                right = next(x for x in letters if x in win)
                wrong = [x for x in letters if x not in win]
                self.random.shuffle(wrong)
                if self.random.random() < skill:
                    order = [right]
                else:
                    order = wrong[:self.random.randint(1, 2)] + [right]
                for seen, letter in enumerate(order):
                    self.c.trat.scratch(view, row, q.position, letter, seen, device=phone)
        s.set_trat_state(rat_id, end, self.u[by])

    def scan(self, rat_id: str, build: int, by: str, missing: int = 1, flagged: int = 3,
             skill: tuple[float, float] = (0.45, 0.95)) -> dict:
        """Fill in the students' sheets of a build like a class would (each student right
        with their own probability; some change an answer or skip a row), leave `missing`
        out, "scan" the fronts and upload them. Returns {"missing": [sheet ids]}."""
        view = self.c.rats.get(rat_id)
        pdf = self.c.builds.pdf(build)
        key = {s.sheet_id: s for s in view.key.sheets}
        sheets = [s for s in self.c.store.answer_key(rat_id).sheets if s.sheet_id in key]
        fronts = _fronts(pdf)
        assert len(fronts) == len(sheets), (len(fronts), len(sheets))
        order = self.rng.permutation(len(sheets))
        left_out = {int(i) for i in order[:missing]}
        odd = {int(i) for i in order[missing:missing + flagged]}
        pages = []
        for i, (page, sheet) in enumerate(zip(fronts, sheets)):
            if i in left_out:
                continue
            img = sim.render_page(pdf, page)
            p = float(self.rng.uniform(*skill))
            rows = len(sheet.questions)

            def choose(pos, n, sheet=sheet, p=p):
                q = sheet.questions[pos - 1]
                right = q.options.index(view.rat.questions[q.question_id].correct)
                if self.random.random() < p:
                    return right
                return self.random.choice([k for k in range(n) if k != right])
            marks = {}
            if i in odd:
                pick = int(self.rng.integers(1, rows + 1))
                marks = {"change_rows": (pick,)} if self.rng.random() < 0.6 else {"skip_rows": (pick,)}
            sim.answer_sheet(img, sheet.option_counts, self.rng, choose=choose, **marks)
            pages.append(sim.scanner_image(img, self.rng, angle=float(self.rng.uniform(-1.2, 1.2)),
                                           shift_mm=tuple(self.rng.uniform(-2, 2, 2)),
                                           upside_down=bool(self.rng.random() < 0.15)))
        pages = [pages[k] for k in self.rng.permutation(len(pages))]
        cid = view.course_id
        up = self.c.uploads.add(cid, f"scan-{view.rat.title.split(' ·')[0].lower().replace(' ', '')}.pdf",
                                sim.scanner_pdf(pages), self.u[by])
        if self.c.uploads.wait(up, timeout=600) != "done":
            raise SystemExit(f"reading the scan of {rat_id} failed")
        return {"missing": [sheets[i].sheet_id for i in left_out]}

    def review(self, rat_id: str, by: str, leave: int = 0) -> None:
        """A TA answers the flagged rows (what is on the paper: here, the right option)
        and accepts each flagged sheet, but `leave` of them for later."""
        s = self.c.store
        view = self.c.rats.get(rat_id)
        todo = [st for st in view.sheets.states() if st["status"] in ("needs_ta", "to_confirm")]
        for st in todo[leave:]:
            sheet = view.sheets[st["sheet_id"]]
            for r in st["rows"]:
                if r["final"] is None:
                    q = sheet.questions[r["position"] - 1]
                    letter = "ABCDE"[q.options.index(view.rat.questions[q.question_id].correct)]
                    s.set_answer(st["sheet_id"], r["position"], letter, "ta", self.u[by])
            s.accept(st["sheet_id"], self.u[by])


def _fronts(pdf: Path) -> list[int]:
    """The pages (1-based) of the students' sheets' fronts: each starts on an odd page;
    the team sheets between them are left out (nobody scans those)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(0, len(doc), 2):
            text = doc[i].get_textpage().get_text_range()
            if "only this side is scanned" in text:
                out.append(i + 1)
        return out
    finally:
        doc.close()


def make(data: Path, url: str) -> None:
    d = Demo(data, url)
    s = d.c.store
    d.people()

    say("TTM4100 2025H, last year's course (it gets archived)…")
    d.course("ttm4100-2025h", "TTM4100", "2025H", "Computer networks", "network-wired",
             {"lars": "admin", "tor": "ta", "frida": "ta"}, students=18, teams=3)
    for file, date in (("ttm4100_rat01_networks.md", "2025-11-13"),
                       ("ttm4100_rat02_throughput.zip", "2025-11-20")):
        rid = d.rat("ttm4100-2025h", file, "lars", date)
        b = d.build(rid, "lars", downloaded_by="frida")
        d.trat(rid, "frida")
        d.scan(rid, b, "frida", missing=0, flagged=2)
        d.review(rid, "tor")
        d.c.rats.close(rid, d.u["lars"])

    say("TTM4100 2026H, this semester…")
    roster = d.course("ttm4100-2026h", "TTM4100", "2026H", "Computer networks", "network-wired",
                      {"lars": "admin", "tor": "ta", "tina": "ta"}, students=24, teams=6)
    say("  RAT 1: done and closed")
    r1 = d.rat("ttm4100-2026h", "ttm4100_rat01_networks.md", "lars", "2026-11-12")
    b = d.build(r1, "lars", downloaded_by="tina")
    d.trat(r1, "tina", skill=0.7)
    gone = d.scan(r1, b, "tina", missing=1, flagged=3)["missing"]
    s.set_no_sheet(gone[0], "absent", 0, d.u["tina"])
    d.review(r1, "tor")
    d.c.rats.close(r1, d.u["lars"])

    say("  RAT 2: scanned, some sheets still to review")
    r2 = d.rat("ttm4100-2026h", "ttm4100_rat02_throughput.zip", "lars", "2026-11-19")
    b = d.build(r2, "lars", downloaded_by="tor")
    d.trat(r2, "tor", skill=0.6)
    team1 = next(r for r in s.team_sheets(r2) if r["team"] == "1")
    first = s.scratches(team_sheet_id=team1["id"])[0]
    s.void_scratch(first["id"], "Tapped by the TA's elbow while helping", d.u["tor"])
    mover = next(st for st in roster if st.team == "3")
    s.set_trat_score(r2, mover.id, 3, "Sat with team 2: the rest of team 3 was away", d.u["tina"])
    d.scan(r2, b, "tor", missing=2, flagged=4)
    d.review(r2, "tor", leave=3)

    say("  RAT 3: printed, ready for class on 3 December (the live tRAT)")
    r3 = d.rat("ttm4100-2026h", "ttm4100_rat03_transport.md", "lars", "2026-12-03")
    d.build(r3, "lars", downloaded_by="lars")

    say("  RAT 4: a draft with problems")
    d.rat("ttm4100-2026h", "ttm4100_rat04_routing.md", "lars")

    say("TTM4200 2026H, another course (Tor is TA here too)…")
    d.course("ttm4200-2026h", "TTM4200", "2026H", "Information security", "shield-halved",
             {"anna": "admin", "tor": "ta"}, students=12, teams=3)
    r = d.rat("ttm4200-2026h", "ttm4200_rat01_security.md", "anna", "2026-11-26")
    b = d.build(r, "anna", downloaded_by="anna")
    d.trat(r, "tor", end="cancelled", upto=2)         # the Wi-Fi went down after two questions
    gone = d.scan(r, b, "tor", missing=1, flagged=2)["missing"]
    s.set_no_sheet(gone[0], "absent", 0, d.u["tor"])  # the sheet got lost: given 0
    d.review(r, "tor")

    say("Archiving TTM4100 2025H…")
    s.archive_course("ttm4100-2025h")    # the students' data goes, the TAs come off: Frida's account goes

# The accounts (all with the password above; the full table is in demo/DEMO_README.md):
#   sigrid@example.org   site admin: every course, Accounts, creates and deletes courses
#   lars@example.org     course admin of TTM4100, this year and last year (archived, read-only)
#   anna@example.org     course admin of TTM4200
#   tor@example.org      TA on two courses: TTM4100 2026H and TTM4200 2026H
#   tina@example.org     TA on TTM4100 2026H
#   frida@example.org    was a TA on TTM4100 2025H only: her account was deleted when that
#                        course was archived, so this login fails, on purpose


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Make the YARATS demo site")
    ap.add_argument("data", nargs="?", default="out/demo", help="a new data folder (default: out/demo)")
    ap.add_argument("--url", help="where phones reach the site (default: http://<this computer>:8001)")
    a = ap.parse_args(argv)
    data = Path(a.data)
    if (data / "yarats.db").exists():
        raise SystemExit(f"{data} has a demo already. To start over: rm -rf {data}")
    url = a.url or f"http://{lan_address()}:8001"
    say(f"Making the demo in {data} (team sheets link to {url})")
    make(data, url)
    say(f"\nDone. Serve it:  yarats-web --data {data} --host 0.0.0.0 --port 8001")
    say(f"Sign in with any account in demo/DEMO_README.md; the password is {PASSWORD}")
    say("Site admin:\tsigrid@example.org")
    say("Course admin (TTM4100):\tlars@example.org")
    say("Course admin (TTM4200):\tanna@example.org")
    say("TA (TTM4100 and TTM4200):\ttor@example.org")
    say("TA (TTM4100):\ttina@example.org")
    say("Deleted (was TA on the archived course):\tfrida@example.org")
    say(f"Password: {PASSWORD}")
    say("More info: demo/DEMO_README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
