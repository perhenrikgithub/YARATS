"""Uploads can't stop the site: text that made regular expressions take quadratic time,
.zip files that unpack to gigabytes, rosters, builds and scans of any size, and request
bodies sent by someone who isn't signed in."""
import io
import time
import zipfile

import pytest

pytest.importorskip("fastapi")
pdfium = pytest.importorskip("pypdfium2")

from fastapi.testclient import TestClient

from yarats import build_sheets, legacy, ratfile, ratmd
from yarats.latex_text import bad_math, to_latex
from yarats.ratfile import RatFileError, Student, load_roster
from yarats.web import builds, limits, mdfiles, ratdoc, uploads

from .conftest import EXAMPLES, sign_in, site_with_course, site_with_sheets

COURSE = "ttm4100-2027v"
SPACES = " " * 300_000


@pytest.fixture
def site(tmp_path):
    app, admin = site_with_course(tmp_path)
    return {"app": app, "admin": admin, "c": app.state.yarats, "tmp": tmp_path}


def quick(f, *args):
    """f(*args) in a second or so: with quadratic time these inputs took minutes to days."""
    start = time.process_time()
    try:
        return f(*args)
    except ratmd.MarkdownError:
        return None
    finally:
        assert time.process_time() - start < 5


# ---- text -------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "<!--" * 80_000, f"name: a{SPACES}b\n## q", f"## q\n![](a){SPACES}x", f"## q{SPACES}{{",
    "## q\n" + "\n" * 300_000, "x\n" * 150_000],
    ids=["comments", "field", "image", "heading", "empty lines", "junk"])
def test_markdown_of_any_shape_is_read_quickly(text):
    got = quick(ratmd.from_markdown, text)
    assert got is None or len(got.warnings) <= ratmd.MAX_WARNINGS + 1


@pytest.mark.parametrize("text", [
    "{" + SPACES, f"---\ntitle: a{SPACES}b\n---\n", f"#\n![](a){SPACES}x\n{{1}} true: a",
    "#\n" + "\n" * 300_000, "#\n{1} true: a\n" + "b\n" * 150_000],
    ids=["option", "field", "image", "empty lines", "long option"])
def test_the_legacy_format_of_any_shape_is_read_quickly(text):
    quick(legacy.is_legacy, text)
    quick(legacy.convert, text)


@pytest.mark.parametrize("mark", ["\\(", "\\[", "$ \\$", "*a ", "**a ", "***a ", "` "])
def test_marks_never_closed_are_quick_to_print(mark):
    quick(to_latex, mark * 50_000)
    quick(bad_math, mark * 50_000)


def test_marks_after_an_unclosed_one_still_work():
    assert to_latex(r"\( a $x$ \[ *b* **c") == r"\textbackslash{}( a $x$ \textbackslash{}[ \emph{b} **c"
    assert to_latex("**a *b* `c`") == r"*\emph{a *b} \texttt{c}"


# ---- imports ----------------------------------------------------------------------------
def _import(site, *files):
    return site["admin"].post(f"/courses/{COURSE}/rats/import", files=[("files", f) for f in files],
                              follow_redirects=False)


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_zip_is_limited_by_its_size_unpacked(site, monkeypatch):
    monkeypatch.setattr(mdfiles, "MAX_UPLOAD", 2_000_000)
    bomb = _zip({f"{n}.pdf": b"0" * 900_000 for n in range(3)} | {"a.md": b"## Q\n- [x] a\n- [ ] b\n"})
    assert len(bomb) < 20_000
    r = _import(site, ("bomb.zip", bomb))
    assert r.status_code == 422 and "larger than" in r.text and "unpacked" in r.text
    half = _zip({"b.pdf": b"0" * 1_500_000, "a.md": b"## Q\n- [x] a\n- [ ] b\n"})
    r = _import(site, ("one.zip", half), ("two.zip", half))                  # together too much
    assert "Imported 1 RAT" in r.text and "unpacked" in r.text


def test_a_text_file_too_large_for_a_rat_is_refused(site, monkeypatch):
    monkeypatch.setattr(mdfiles, "MAX_TEXT_FILE", 1000)
    r = _import(site, ("big.md", b"## Q\n- [x] a\n- [ ] b\n" + b"> note\n" * 200))
    assert r.status_code == 422 and "too large to be a RAT" in r.text
    assert _import(site, ("big.txt", b"#\nQ\n{1} true: a\n" * 100)).status_code == 422


def test_a_course_has_so_many_drafts(site, monkeypatch):
    monkeypatch.setattr(ratdoc, "MAX_DRAFTS", 2)
    new = f"/courses/{COURSE}/rats/new"
    assert [site["admin"].post(new, follow_redirects=False).status_code for _ in range(3)] == [303, 303, 409]
    r = _import(site, ("a.md", b"## Q\n- [x] a\n- [ ] b\n"))
    assert r.status_code == 422 and "2 drafts already" in r.text


def test_images_of_one_rat_are_limited_and_replaced_ones_go(site, monkeypatch):
    from yarats.web import editor
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    monkeypatch.setattr(editor, "MAX_IMAGES", 2)
    site["admin"].post(f"/courses/{COURSE}/rats/new")
    [rat] = site["c"].store.rats(COURSE)
    url = f"/api/rats/{rat['id']}/images"
    codes = [site["admin"].post(url, files={"image": ("a.png", png)}).status_code for _ in range(3)]
    assert codes == [200, 200, 409]
    md = b"## Q\n\n![](x.png)\n\n- [x] a\n- [ ] b\n"
    r = site["admin"].post(f"/rats/{rat['id']}/import",
                           files=[("files", ("a.md", md)), ("files", ("x.png", png))])
    assert r.status_code == 200
    assert len(list((site["tmp"] / "data" / "images" / rat["id"]).iterdir())) == 1


def test_a_full_disk_takes_no_more_files(site, monkeypatch):
    monkeypatch.setattr(limits, "MIN_FREE", 10**18)
    r = _import(site, ("a.md", b"## Q\n- [x] a\n- [ ] b\n"))
    assert r.status_code == 409 and "disk is almost full" in r.text
    with pytest.raises(uploads.UploadError, match="almost full"):
        site["c"].uploads.add(COURSE, "a.pdf", _pdf(1))


# ---- rosters ----------------------------------------------------------------------------
def test_a_roster_has_limits(tmp_path, monkeypatch):
    f = tmp_path / "r.csv"
    head = "name,canvas_user_id,login_id,sections,group_name\n"
    f.write_text(head + f"{'x' * 201},1,a,s,Team 1\n")
    with pytest.raises(RatFileError, match="student 1 has"):
        load_roster(f)
    f.write_text(head + f"{'x' * 200_000},1,a,s,Team 1\n")                 # more than the csv module takes
    with pytest.raises(RatFileError, match="can be read"):
        load_roster(f)
    monkeypatch.setattr(ratfile, "MAX_STUDENTS", 2)
    f.write_text(head + "".join(f"S{n},{n},a,s,Team 1\n" for n in range(3)))
    with pytest.raises(RatFileError, match="at most 2"):
        load_roster(f)


def test_one_roster_preview_waits_per_person(site):
    csv = "name,canvas_user_id,login_id,sections,group_name\nKari,1,kari,s,Team 1\n"
    for _ in range(3):
        r = site["admin"].post(f"/courses/{COURSE}/students/preview", files={"roster": ("g.csv", csv)})
        assert r.status_code == 200
    assert len(list((site["tmp"] / "data" / "tmp").glob("roster-*.json"))) == 1


# ---- builds -----------------------------------------------------------------------------
@pytest.fixture
def class_site(tmp_path, monkeypatch):
    monkeypatch.setattr(builds.shutil, "which", lambda name: name)            # no LaTeX needed here
    return site_with_sheets(tmp_path, EXAMPLES / "test_example.json",
                            [Student("s1", "Kari Nordmann", "kari", "1"),
                             Student("s2", "Ola Ås", "ola", "1")])


def test_a_build_of_too_much_text_is_given_up(class_site, monkeypatch):
    b, rid = class_site["c"].builds, class_site["rat"].id
    monkeypatch.setattr(builds, "MAX_TEX", 5000)
    build = b.start(rid)
    assert b.wait(build) == "failed"
    assert "too long to build" in class_site["c"].store.build(build)["error"]


def test_builds_wait_for_a_turn_and_a_course_has_so_many(class_site, monkeypatch):
    b, rid, store = class_site["c"].builds, class_site["rat"].id, class_site["c"].store
    ran = []

    def compile_pdf(tex, **kw):
        ran.append(kw["timeout"])
        raise RuntimeError("stop here")
    monkeypatch.setattr(builds, "compile_pdf", compile_pdf)
    for _ in range(builds.RUNNING):
        b._slots.acquire()
    build = b.start(rid)
    time.sleep(0.2)
    assert not ran and store.build(build)["state"] == "building"
    monkeypatch.setattr(builds, "COURSE_BUILDS", 1)
    class_site["staff"].post(f"/courses/{class_site['course']}/rats/copy", data={"source": rid})
    with pytest.raises(RatFileError, match="already running|under way"):
        b.start(rid)
    for _ in range(builds.RUNNING):
        b._slots.release()
    assert b.wait(build) == "failed" and ran and ran[0] >= build_sheets.TIMEOUT


def test_latex_that_never_ends_is_stopped(tmp_path):
    if not build_sheets.shutil.which("pdflatex"):
        pytest.skip("pdflatex not installed")
    tex = tmp_path / "loop.tex"
    tex.write_text(r"\documentclass{article}\begin{document}\def\x{\x}\x\end{document}")
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="stopped after 2 seconds"):
        build_sheets.compile_pdf(tex, background=True, progress=lambda n: None, timeout=2)
    assert time.monotonic() - start < 20


# ---- scans ------------------------------------------------------------------------------
def _pdf(pages: int) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(100, 100)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def test_a_pdf_and_a_course_have_so_many_pages(site, monkeypatch):
    up = site["c"].uploads
    monkeypatch.setattr(uploads, "MAX_PAGES", 5)
    with pytest.raises(uploads.UploadError, match="6 pages: at most 5"):
        up.add(COURSE, "a.pdf", _pdf(6))
    monkeypatch.setattr(up, "_read", lambda uid: None)                        # nothing gets read
    monkeypatch.setattr(uploads, "MAX_WAITING", 8)
    up.add(COURSE, "a.pdf", _pdf(5))
    with pytest.raises(uploads.UploadError, match="5 pages of this course are still"):
        up.add(COURSE, "b.pdf", _pdf(5))


def test_a_long_upload_lets_the_others_have_a_turn(site, monkeypatch):
    up, store = site["c"].uploads, site["c"].store
    monkeypatch.setattr(uploads, "TURN", 2)
    order, take, both_in = [], up.take, uploads.threading.Event()

    def watch(uid, p, user=None):
        both_in.wait(10)
        order.append((uid, p.page))
        take(uid, p, user)
    monkeypatch.setattr(up, "take", watch)
    long = up.add(COURSE, "long.pdf", _pdf(5))
    short = up.add(COURSE, "short.pdf", _pdf(1))
    both_in.set()
    assert up.wait(long) == up.wait(short) == "done"
    assert order == [(long, 1), (long, 2), (short, 1), (long, 3), (long, 4), (long, 5)]
    assert [p["page"] for p in store.pages(upload_id=long)] == [1, 2, 3, 4, 5]


# ---- request bodies ---------------------------------------------------------------------
def test_the_limits_by_path():
    assert limits.body_limit("/courses/a/uploads", signed_in=False) == limits.ANONYMOUS
    assert limits.body_limit("/courses/a/uploads", True) == 1000 * limits.MB
    assert limits.body_limit("/rats/a/import", True) == limits.body_limit("/courses/a/rats/import", True) \
        == 65 * limits.MB > mdfiles.MAX_UPLOAD
    assert limits.body_limit("/courses/a/uploads/x", True) == limits.OTHER
    assert limits.body_limit("/login", True) == limits.OTHER


def test_a_large_body_needs_a_signed_in_user(site):
    stranger = TestClient(site["app"])
    big = {"files": ("a.pdf", b"%PDF" + b"0" * 100_000)}
    assert stranger.post(f"/courses/{COURSE}/uploads", files=big).status_code == 413
    page = stranger.post("/login", files=big, headers={"Accept": "text/html"})
    assert page.status_code == 413 and "Too large" in page.text and "64 KB" in page.text
    r = site["admin"].post(f"/courses/{COURSE}/uploads", files=big)          # taken, and found wanting
    assert r.status_code == 200 and "could not be opened as a PDF" in r.text


def test_a_body_that_doesnt_say_its_size_is_cut_off(site, monkeypatch):
    sent = []

    def chunks(n):
        for _ in range(n):
            sent.append(1)
            yield b"0" * 10_000
    stranger = TestClient(site["app"])
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    assert stranger.post("/login", content=chunks(20), headers=form).status_code == 413
    monkeypatch.setattr(limits, "OTHER", 150_000)
    url = f"/courses/{COURSE}/scores/settings"
    assert site["admin"].post(url, content=chunks(20), headers=form).status_code == 413
    assert site["admin"].post(url, content=chunks(2), headers=form).status_code != 413


def test_signing_in_is_not_held_up_by_the_limit(site):
    sign_in(TestClient(site["app"]), "ta@example.com", course=COURSE)
