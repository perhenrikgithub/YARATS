"""Frank's legacy format (.txt files, yarats/legacy.py): converted to Markdown on import,
PDF figures turned into PNGs; and a course's RATs exported as one .zip and imported
into another course."""
import io
import zipfile

import pytest

from yarats.legacy import convert, is_legacy
from yarats.ratmd import from_markdown

LEGACY = r"""---
title: "RAT 4: State Machines"
---

#

What is the difference between normal states and pseudostates?

{1} true: Pseudo states are transient.
{2} fake: Pseudo states are only seldomly used.
{2} fake: Pseudo states are a shorthand
for simple states.

#

Assume the state machine below is in state \textbf{A}. What happens on e3?

![](figures/stm-4.pdf)

{1} fake: Nothing happens.
{1} true: The exit action increases $x$ to 6.

#

Which statement is \emph{true}?

{4} true: A state can declare any number of entry actions.
{3} fake: Executing a transition can take a long time.
"""


def test_the_legacy_format_reads_as_markdown():
    assert is_legacy(LEGACY) and not is_legacy("rat_number: 1\n---\n## Q\n- [x] a\n- [ ] b\n")
    got = from_markdown(convert(LEGACY))
    assert (got.number, got.topic, got.warnings) == (4, "State Machines", [])
    q1, q2, q3 = got.questions
    assert q1["text"] == "What is the difference between normal states and pseudostates?"
    assert [o["text"] for o in q1["options"]] == ["Pseudo states are transient.",
                                                  "Pseudo states are only seldomly used.",
                                                  "Pseudo states are a shorthand\nfor simple states."]
    assert q1["correct"] == q1["options"][0]["id"]
    assert q2["text"] == "Assume the state machine below is in state **A**. What happens on e3?"
    assert q2["image"] == "figures/stm-4.pdf"
    assert q2["correct"] == q2["options"][1]["id"]                    # the true one, wherever it is
    assert q3["text"] == "Which statement is *true*?" and q3["image"] is None


# ---- in the site ------------------------------------------------------------------------
pytest.importorskip("fastapi")
pdfium = pytest.importorskip("pypdfium2")
from .test_editor import COURSE, site  # noqa: E402,F401  (the fixture)


def _pdf() -> bytes:
    """A small one-page PDF."""
    doc = pdfium.PdfDocument.new()
    doc.new_page(200, 100)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_legacy_zip_with_pdf_figures_imports(site):  # noqa: F811
    c = site["admin"]
    data = _zip({"rat4/questions.txt": LEGACY, "rat4/figures/stm-4.pdf": _pdf(),
                 "rat4/README.txt": "Not a RAT: left alone."})
    zipped = [("files", ("rat4.zip", data, "application/zip"))]
    r = c.post(f"/courses/{COURSE}/rats/import", files=zipped, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/rats/{COURSE}-rat04/edit"
    doc = c.get(f"/api/rats/{COURSE}-rat04").json()
    assert (doc["topic"], len(doc["questions"])) == ("State Machines", 3)
    image = doc["questions"][1]["image"]
    assert image.endswith(".png") and c.get(doc["questions"][1]["image_url"]).content.startswith(b"\x89PNG")

    loose = c.post(f"/courses/{COURSE}/rats/import", files=[
        ("files", ("questions.txt", LEGACY.encode(), "text/plain"))])           # the figure missing
    assert loose.status_code == 200 and "Converted from Frank" in loose.text
    assert "stm-4.pdf wasn" in loose.text


def test_a_pdf_image_in_the_editor(site):  # noqa: F811
    c = site["admin"]
    rat_id = c.post(f"/courses/{COURSE}/rats/new", follow_redirects=False).headers["location"].split("/")[2]
    r = c.post(f"/api/rats/{rat_id}/images", files={"image": ("fig.pdf", _pdf(), "application/pdf")})
    assert r.status_code == 200 and r.json()["name"].endswith(".png")
    broken = {"image": ("fig.pdf", b"%PDF-broken", "application/pdf")}
    assert c.post(f"/api/rats/{rat_id}/images", files=broken).status_code == 422


def test_a_courses_rats_export_and_import_into_another_course(site):  # noqa: F811
    c, store = site["admin"], site["store"]
    data = _zip({"questions.txt": LEGACY, "figures/stm-4.pdf": _pdf()})
    c.post(f"/courses/{COURSE}/rats/import", files=[("files", ("rat4.zip", data, "application/zip"))])
    two = b"name: Two\nrat_number: 2\n---\n## Q\n- [x] a\n- [ ] b\n"
    c.post(f"/courses/{COURSE}/rats/import", files=[("files", ("x.md", two, "text/markdown"))])
    assert "Download all RATs (.zip)" in c.get(f"/courses/{COURSE}").text
    z = c.get(f"/courses/{COURSE}/rats.zip")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z.content)) as f:
        names = f.namelist()
    assert f"{COURSE}-rat02/{COURSE}-rat02.md" in names and f"{COURSE}-rat04/{COURSE}-rat04.md" in names
    assert any(n.startswith(f"{COURSE}-rat04/figures/") and n.endswith(".png") for n in names)

    store.add_course("ttm4100-2028v", "TTM4100", "2028V")
    store.set_role("ttm4100-2028v", store.user_by_email("boss@example.com")["id"], "admin")
    everything = [("files", ("all.zip", z.content, "application/zip"))]
    r = c.post("/courses/ttm4100-2028v/rats/import", files=everything)
    assert r.status_code == 200 and "Imported 2 RATs" in r.text
    copy = c.get("/api/rats/ttm4100-2028v-rat04").json()
    assert len(copy["questions"]) == 3 and copy["questions"][1]["image_url"]
    assert c.get(copy["questions"][1]["image_url"]).content.startswith(b"\x89PNG")
    assert [r["number"] for r in store.rats("ttm4100-2028v")] and store.rat("ttm4100-2028v-rat02")

    store.archive_course(COURSE)                                    # an archived course's RATs too
    assert c.get(f"/courses/{COURSE}/rats.zip").status_code == 200
    assert "Download all RATs (.zip)" in c.get(f"/courses/{COURSE}").text
