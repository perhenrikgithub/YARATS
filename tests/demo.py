"""A simulated class to try the website with, before there is a printer to scan on.

    python -m tests.demo out/demo [--students 60]

Writes, in the folder: a roster of fictional students, their sheets and answer key
for the example RAT, and scans.pdf: a two-sided scan of the stack, shuffled, some
pages upside down. Most sheets are clean; some have a changed answer or an empty
row (flagged), a few are blank, one has a scuffed QR code (couldn't read), and a few
students' sheets are missing (not scanned). Then:

    python -m yarats.web --data out/demo/data adduser you@example.com --name You --site-admin
    python -m yarats.web --data out/demo/data --rat examples/test_example.json \
        --key out/demo/ttm4100-2027v-rat03_key.json

then sign in and upload out/demo/scans.pdf on the course page (TTM4100 2027V).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from yarats.build_sheets import build
from yarats.key import AnswerKey
from yarats.scan.pdf import page_count

from . import scan_sim as sim

ROOT = Path(__file__).resolve().parent.parent
FIRST = ["Ane", "Jonas", "Ingrid", "Sindre", "Thea", "Eirik", "Nora", "Mathias", "Sofie", "Henrik", "Emma",
         "Magnus", "Ida", "Kristian", "Maja", "Ola", "Sara", "Tobias", "Live", "Even", "Hedda", "Aksel"]
LAST = ["Holm", "Solberg", "Næss", "Vik", "Moen", "Berg", "Haugen", "Dahl", "Lie", "Strand", "Bakke",
        "Ås", "Lunde", "Eide", "Nygård", "Aasen", "Øien", "Rønning", "Sæther", "Tangen", "Engen"]


def roster(n: int, rng) -> dict:
    names, students = set(), []
    while len(students) < n:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name in names:
            continue
        names.add(name)
        k = len(students) + 1
        students.append({"id": f"demo{k:03d}", "name": name, "student_no": str(500000 + k),
                         "team": (k - 1) // 6 + 1})
    return {"students": students}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build a simulated class and its scanned PDF")
    ap.add_argument("out", help="folder to write to")
    ap.add_argument("--students", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    rng = np.random.default_rng(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "roster.json").write_text(json.dumps(roster(a.students, rng), ensure_ascii=False, indent=1))
    res = build(ROOT / "examples" / "test_example.json", out / "roster.json", out)
    key = AnswerKey.load(res["key"])

    n, total = len(key.sheets), page_count(res["pdf"])
    order = rng.permutation(n)
    missing, blank = set(order[:3]), set(order[3:5])
    flagged, scuffed = set(order[5:5 + n // 6]), order[5 + n // 6]
    pages = []
    for i, sheet in enumerate(key.sheets):
        if i in missing:
            continue
        front = sim.render_page(res["pdf"], 2 * i + 1)
        if i not in blank:
            rows = len(sheet.questions)
            marks = {}
            if i in flagged:
                pick = int(rng.integers(1, rows + 1))
                marks = {"change_rows": (pick,)} if rng.random() < 0.7 else {"skip_rows": (pick,)}
            sim.answer_sheet(front, sheet.option_counts, rng, **marks)
        if i == scuffed:
            sim.blank_qr(front)
        sides = [front] + ([sim.render_page(res["pdf"], 2 * i + 2)] if 2 * i + 2 <= total else [])
        for img in sides:                    # fronts are on odd pages; the last sheet may have no back
            pages.append(sim.scanner_image(img, rng, angle=float(rng.uniform(-1.2, 1.2)),
                                           shift_mm=tuple(rng.uniform(-2, 2, 2)),
                                           upside_down=bool(rng.random() < 0.1)))
    pages = [pages[k] for k in rng.permutation(len(pages))]      # a stack dropped and picked up again
    (out / "scans.pdf").write_bytes(sim.scanner_pdf(pages))
    print(f"{n} students, {len(pages)} pages: {len(missing)} missing, {len(blank)} blank, "
          f"{len(flagged)} with a changed answer or an empty row, 1 with a scuffed QR code")
    print(f"key:  {res['key']}\nscan: {out / 'scans.pdf'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
