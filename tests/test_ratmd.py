"""RATs as Markdown: the syntax (yarats/ratmd.py), and importing and downloading in the site."""
import io
import json
import zipfile
from pathlib import Path

import pytest

from yarats.ratmd import MarkdownError, from_markdown, to_markdown

EXAMPLE = Path(__file__).parent.parent / "examples" / "test_example.md"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32

SAMPLE = r"""<!-- written by hand -->
---
name: "Transport layer"
date: 2027-02-10
rat_number: 4
---

## Which layer is **responsible** for $\frac{1}{2}$?

\- [x] a text line, not an option
\## not a question

![](figs/layers.png){width=small}

- [ ] Network
- [x] Transport
  layer
- [ ] Link

> note one
> note two

##   Second
- [x] yes
- [ ] no
"""


def test_reading():
    r = from_markdown(SAMPLE)
    assert (r.number, r.topic, r.date, r.warnings) == (4, "Transport layer", "2027-02-10", [])
    q1, q2 = r.questions
    assert q1["text"] == ("Which layer is **responsible** for $\\frac{1}{2}$?\n\n"
                          "- [x] a text line, not an option\n## not a question")
    assert [o["text"] for o in q1["options"]] == ["Network", "Transport\nlayer", "Link"]
    assert (q1["correct"], q1["note"], q1["image"]) == ("b", "note one\nnote two", "figs/layers.png")
    assert (q2["id"], q2["text"], q2["correct"], q2["image"]) == ("q02", "Second", "a", None)


def test_what_isnt_understood_is_listed_and_the_rest_read():
    r = from_markdown("name: Untitled\nauthor: me\ndate: soon\nrat_number: four\n---\n"
                      "## Text\n- [x] a\n- [x] b\nstray\n- [ ] c\n- [ ] d\n- [ ] e\n- [ ] f\n"
                      "## No options\n##\n- [ ] only one\n")
    assert (r.number, r.topic, r.date) == (None, "Untitled", "")
    assert r.warnings == [
        "Line 2: not understood before the first question (## starts one), so it is ignored",
        "Line 3: the date must be YYYY-MM-DD, so it is left out",
        "Line 4: rat_number must be a whole number, so it is left out",
        "Question 1 (line 9): text after the options is ignored (indent it to continue the option above)",
        "Question 1 (line 6): 6 options: at most 5, so the rest are left out",
        "Question 1 (line 6): 2 options marked [x]: the first is the correct one",
        "Question 2 (line 14): no options (lines like “- [ ] …”), so empty ones are added",
        "Question 3 (line 15): fewer than 2 options, so an empty one is added"]
    assert [q["text"] for q in r.questions] == ["Text", "No options", ""]
    assert [len(q["options"]) for q in r.questions] == [5, 4, 2]
    assert [q["correct"] for q in r.questions] == ["a", None, None]
    with pytest.raises(MarkdownError):
        from_markdown("name: One\n---\nNo questions here.\n")


def test_writing_reads_back_the_same():
    r = from_markdown(SAMPLE)
    again = from_markdown(to_markdown(r.number, r.topic, r.date, r.questions))
    assert (again.number, again.topic, again.date, again.questions, again.warnings) == (
        r.number, r.topic, r.date, r.questions, [])
    tricky = [{"id": "q01", "where": "both",
               "text": "# looks like a title\n> looks like a note\n\\# escaped already\n## not one\n$5",
               "note": "", "correct": "a",
               "options": [{"id": "a", "text": "- [x] odd"}, {"id": "b", "text": "b"}],
               "image": None}]
    assert from_markdown(to_markdown(None, "", None, tricky)).questions == tricky
    text = to_markdown(4, "Transport layer", "2027-02-10", r.questions)
    assert text.startswith("name: Transport layer\ndate: 2027-02-10\nrat_number: 4\n---\n## Which layer is ")
    assert "\n## Second\n" in text


def test_the_example_rat_is_kept_in_markdown_too():
    """examples/test_example.md is examples/test_example.json written as Markdown."""
    data = json.loads(EXAMPLE.with_suffix(".json").read_text())
    r = from_markdown(EXAMPLE.read_text())
    assert r.warnings == [] and len(r.questions) == len(data["questions"])
    for q, src in zip(r.questions, data["questions"]):
        assert q["text"] == src["stem"].strip()
        assert [o["text"] for o in q["options"]] == [o["text"] for o in src["options"]]
        assert q["options"][[o["id"] for o in src["options"]].index(src["correct"])]["id"] == q["correct"]


# ---- in the site ------------------------------------------------------------------------
pytest.importorskip("fastapi")
from .test_editor import COURSE, site  # noqa: E402,F401  (the fixture)


def _import(c, *files):
    return c.post(f"/courses/{COURSE}/rats/import", files=[("files", f) for f in files],
                  follow_redirects=False)


def test_import_and_download(site):  # noqa: F811
    c, store = site["admin"], site["store"]
    md = SAMPLE.replace("Second\n", "Second\n\n![](missing.png)\n")
    r = _import(c, ("rat4.md", md.encode()), ("layers.png", PNG))
    assert r.status_code == 200 and "Imported 1 RAT" in r.text and "RAT 4 · Transport layer" in r.text
    assert "missing.png wasn" in r.text                                   # listed, the rest imported
    rat_id = f"{COURSE}-rat04"
    doc = c.get(f"/api/rats/{rat_id}").json()
    assert (doc["number"], doc["date"], doc["state"], len(doc["questions"])) == (4, "2027-02-10", "draft", 2)
    q1 = doc["questions"][0]
    assert c.get(q1["image_url"]).content == PNG
    assert doc["questions"][1]["image"] is None

    z = c.get(f"/rats/{rat_id}/markdown")                                   # with an image: a .zip
    assert z.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z.content)) as f:
        names = f.namelist()
        text = f.read(f"{rat_id}.md").decode()
    assert f"figures/{q1['image']}" in names and f"![](figures/{q1['image']})" in text

    again = _import(c, ("back.zip", z.content))                             # a .zip imports back
    assert "RAT 4 exists already in the course: this is RAT 5" in again.text
    doc5 = c.get(f"/api/rats/{COURSE}-rat05").json()
    assert [q["text"] for q in doc5["questions"]] == [q["text"] for q in doc["questions"]]
    assert c.get(doc5["questions"][0]["image_url"]).content == PNG
    assert doc5["questions"][0]["image"] != q1["image"]                      # its own copy

    plain = _import(c, ("plain.md", b"rat_number: 9\n---\n## Q\n- [x] a\n- [ ] b\n"))
    assert plain.status_code == 303 and plain.headers["location"] == f"/rats/{COURSE}-rat09/edit"
    md9 = c.get(f"/rats/{COURSE}-rat09/markdown")
    assert md9.headers["content-type"].startswith("text/markdown")
    assert md9.text.startswith("name:\nrat_number: 9\n---\n## Q\n")

    bad = _import(c, ("x.md", b"no questions"))
    assert bad.status_code == 422 and "No questions found" in bad.text
    assert _import(c, ("x.md", b"\xff\xfe\x00")).status_code == 422
    assert _import(c, ("x.pdf", b"%PDF")).status_code == 422
    assert store.rat(f"{COURSE}-rat10") is None


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_several_rats_at_once(site):  # noqa: F811
    c = site["admin"]
    other_png = PNG + b"other"
    semester = _zip({
        "rats/rat02/rat02.md": "name: IP\nrat_number: 2\n---\n## Q\n![](figures/fig.png)\n- [x] a\n- [ ] b",
        "rats/rat02/figures/fig.png": PNG,
        "rats/rat03/rat03.md": "name: MPLS\nrat_number: 3\n---\n## Q\n![](figures/fig.png)\n- [x] a\n- [ ] b",
        "rats/rat03/figures/fig.png": other_png,                   # the same name: each finds its own
        "rats/notes.md": "Just notes, no questions",
        "__MACOSX/rats/._rat02.md": "junk",
    })
    r = _import(c, ("semester.zip", semester), ("untitled.md", b"## Q\n- [x] a\n- [ ] b\n"),
                ("broken.zip", b"PK\x03\x04 not really"))
    assert r.status_code == 200 and "Imported 3 RATs" in r.text
    assert "semester.zip › rats/notes.md: not imported" in r.text and "No questions found" in r.text
    assert "broken.zip: not imported" in r.text
    two, three = (c.get(f"/api/rats/{COURSE}-rat0{n}").json() for n in (2, 3))
    assert (two["topic"], three["topic"]) == ("IP", "MPLS")
    assert c.get(two["questions"][0]["image_url"]).content == PNG
    assert c.get(three["questions"][0]["image_url"]).content == other_png
    assert c.get(f"/api/rats/{COURSE}-rat04").json()["number"] == 4    # no number: after the others

    only_images = _import(c, ("fig.png", PNG))
    assert only_images.status_code == 422 and "No RAT in these files" in only_images.text
    assert "No .md file in the .zip" in _import(c, ("x.zip", _zip({"a.png": PNG}))).text


def test_the_template_imports_as_it_is(site):  # noqa: F811
    c = site["admin"]
    t = c.get(f"/courses/{COURSE}/rats/template.md")
    assert t.headers["content-disposition"] == f'attachment; filename="{COURSE}-rat01.md"'
    got = from_markdown(t.text)
    assert (got.number, got.topic, len(got.questions)) == (None, "The RAT's name", 2)
    assert got.warnings == ["Line 17: the date must be YYYY-MM-DD, so it is left out"]   # until filled in
    generic = c.get("/help/markdown/template.md")                           # the help page's link
    assert generic.text.startswith("<!--\n  a RAT to fill in")
    assert from_markdown(generic.text).questions == got.questions


def test_only_admins_import(site):  # noqa: F811
    from fastapi.testclient import TestClient

    from .conftest import sign_in
    ta = TestClient(site["app"])
    sign_in(ta, "ta@example.com", course=COURSE)
    assert _import(ta, ("rat.md", b"## Q\n- [x] a\n- [ ] b\n")).status_code == 403
    assert ta.get(f"/courses/{COURSE}/rats/template.md").status_code == 403
    new = site["admin"].post(f"/courses/{COURSE}/rats/new", follow_redirects=False)
    rat_id = new.headers["location"].split("/")[2]
    assert ta.get(f"/rats/{rat_id}/markdown").status_code == 200           # TAs see the questions anyway
    assert "Import .md / .zip" in site["admin"].get(f"/courses/{COURSE}").text
    assert ta.get("/help/markdown").status_code == 404                   # for those who write RATs
    assert "Drafting RATs in a text editor" not in ta.get("/help").text
    assert ta.get("/help/markdown/template.md").status_code == 404
    admin_help = site["admin"].get("/help/markdown")
    assert "<pre" in admin_help.text and "Drafting RATs in a text editor" in admin_help.text


def test_importing_into_a_draft_from_the_editor(site):  # noqa: F811
    admin = site["admin"]
    new = admin.post(f"/courses/{COURSE}/rats/new", follow_redirects=False)
    rat_id = new.headers["location"].split("/")[2]
    assert "Import .md / .zip" in admin.get(f"/rats/{rat_id}/edit").text
    md = (b"name: Imported\ndate: 2027-02-01\nrat_number: 7\n---\n## What?\n- [x] a\n- [ ] b\n\n"
          b"## Why?\n- [ ] c\n- [x] d\n")
    one = [("files", ("rat.md", md, "text/markdown"))]
    r = admin.post(f"/rats/{rat_id}/import", files=one, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/rats/{rat_id}/edit"
    doc = admin.get(f"/api/rats/{rat_id}").json()
    assert (doc["number"], doc["topic"], doc["date"]) == (7, "Imported", "2027-02-01")
    assert len(doc["questions"]) == 2
    two = [("files", ("a.md", md, "text/markdown")), ("files", ("b.md", md, "text/markdown"))]
    assert admin.post(f"/rats/{rat_id}/import", files=two).status_code == 422   # one at a time
    from fastapi.testclient import TestClient

    from .conftest import sign_in
    ta = TestClient(site["app"])
    sign_in(ta, "ta@example.com", course=COURSE)
    assert ta.post(f"/rats/{rat_id}/import", files=one).status_code == 403


def test_pages_are_never_kept_by_the_browser(site):  # noqa: F811
    admin = site["admin"]
    assert admin.get(f"/courses/{COURSE}").headers["cache-control"] == "no-store"   # back shows new drafts
    assert "no-store" not in (admin.get("/static/app.css").headers.get("cache-control") or "")


def test_team_rat_no_and_questions_on_one_rat_only():
    q = "\n- [x] a\n- [ ] b\n"
    r = from_markdown("team_rat: no\n---\n## A {iRAT only}" + q + "## B {tRAT only}" + q + "## C" + q)
    assert r.has_trat is False and [x["where"] for x in r.questions] == ["both", "trat", "both"]
    assert from_markdown("## A {iRAT only}" + q).has_trat is False        # every one iRAT only: the same
    r = from_markdown("team_rat: yes\n## A {iRAT only}" + q + "## B" + q)
    assert r.has_trat is True and [x["where"] for x in r.questions] == ["irat", "both"]
    assert from_markdown("## A" + q).has_trat is None                     # not said: as it is
    assert from_markdown("team_rat: maybe\n## A" + q).warnings == [
        "Line 1: team_rat must be yes or no, so it is left out"]
    text = to_markdown(None, "x", None, r.questions, has_trat=False)
    assert "team_rat: no\n---" in text and "{iRAT only}" not in text
