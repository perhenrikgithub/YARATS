"""RATs as Markdown files (the syntax: yarats/ratmd.py, and /help/markdown).

    POST /courses/<id>/rats/import  .md files and their images, and/or .zip files of them:
                                    every .md becomes a draft
    POST /rats/<id>/import          from the editor: one .md (or .zip) replaces a draft's
                                    questions, topic and date
    GET  /rats/<id>/markdown        the RAT as .md, or as a .zip with its images
    GET  /courses/<id>/rats.zip     every RAT of the course, a folder each (.md and images),
                                    to import into another course (admins; archived too)
    GET  /courses/<id>/rats/template.md  an empty RAT to write in a text editor

Each .md becomes a draft like *New RAT*: its number if that is free, else the next one.
A .txt in Frank's legacy format (yarats/legacy.py) is converted to Markdown first, and
a PDF figure becomes a PNG (ratdoc.pdf_to_png).
An image is looked for by its path from the .md (`![](figures/fig.png)` next to it in the
.zip), else by its file name. What wasn't understood is listed per file, with line
numbers, and the rest is imported; a file that can't be read doesn't stop the others.
"""
from __future__ import annotations

import io
import json
import posixpath
import secrets
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ..legacy import convert as convert_legacy
from ..legacy import is_legacy
from ..ratmd import MarkdownError, from_markdown, template, title_of, to_markdown, wanted_number
from .auth import csrf_protect, require_user
from .context import ctx
from .limits import disk_full
from .ratdoc import (
    MAX_IMAGE,
    DocError,
    create_draft,
    doc_of,
    image_ext,
    images_dir,
    other_numbers,
    pdf_to_png,
    split_lists,
)

router = APIRouter(dependencies=[Depends(csrf_protect)])
MAX_UPLOAD = 60 * 1024 * 1024          # all the files of one import together, unpacked too
MAX_TEXT_FILE = 1024 * 1024            # one .md or .txt (a RAT is a few KB)
MAX_FILES = 300
MAX_RATS = 30
TEXT = (".md", ".markdown")
LEGACY = (".txt",)                     # Frank's legacy format, when the file is in it
IMAGES = (".png", ".jpg", ".jpeg", ".pdf")


@dataclass
class Bundle:
    """Files that came together: one .zip, or the loose files of the upload.
    `files`: {path: bytes} (a loose file's path is its name)."""
    name: str
    files: dict[str, bytes] = field(default_factory=dict)
    _rats: list[str] | None = None     # markdown()'s answer: asked for once every file is in

    def markdown(self) -> list[str]:
        """The RATs in the bundle: .md files, and .txt files in Frank's legacy format."""
        if self._rats is None:
            self._rats = sorted(p for p, data in self.files.items() if p.lower().endswith(TEXT)
                                or (p.lower().endswith(LEGACY) and len(data) <= MAX_TEXT_FILE
                                    and is_legacy(data.decode("utf-8", "replace"))))
        return self._rats

    def image(self, md: str, ref: str) -> bytes | None:
        """The image `ref` of the .md at `md`: by its path from the .md's folder, else by its name."""
        path = posixpath.normpath(posixpath.join(posixpath.dirname(md), ref.split("?")[0]))
        if path in self.files:
            return self.files[path]
        name = PurePosixPath(ref).name
        near = sorted((p for p in self.files if PurePosixPath(p).name == name),
                      key=lambda p: (not p.startswith(posixpath.dirname(md)), p))
        return self.files[near[0]] if near else None


@dataclass
class Result:
    source: str                        # "rats.zip › rat02/rat02.md", or the file's name
    rat_id: str = ""
    title: str = ""
    count: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    legacy: bool = False                # converted from Frank's legacy format


def read_uploads(uploads: list[UploadFile]) -> tuple[list[Bundle], list[Result]]:
    """The uploads as bundles, and the files that couldn't be read at all."""
    loose, bundles, failed, total, unpacked = Bundle(""), [], [], 0, 0
    for up in uploads[:MAX_FILES]:
        name = PurePosixPath(up.filename or "file").name
        data = up.file.read(MAX_UPLOAD + 1 - total)
        total += len(data)
        if total > MAX_UPLOAD:
            failed.append(Result(name, error=f"The files together are larger than {MAX_UPLOAD // 2**20} MB. "
                                             "Import them in parts."))
            break
        if zipfile.is_zipfile(io.BytesIO(data)):
            try:
                bundles.append(_unzip(name, data, MAX_UPLOAD - unpacked))
                unpacked += sum(map(len, bundles[-1].files.values()))
            except (zipfile.BadZipFile, ValueError) as e:
                failed.append(Result(name, error=str(e) or "The .zip couldn't be read."))
        elif name.lower().endswith(TEXT + LEGACY + IMAGES):
            loose.files[name] = data
        else:
            failed.append(Result(name, error="Not a .md, .txt, .zip or image file."))
    if loose.files:
        if not loose.markdown():
            if not bundles:
                failed.append(Result(", ".join(loose.files), error=(
                    "No RAT in these files (a .md, or a .txt in Frank's legacy format): choose it "
                    "together with its images, or import a .zip with both.")))
        else:
            bundles.insert(0, loose)
    for b in bundles:
        if b.name and not b.markdown():
            failed.append(Result(b.name, error="No .md file in the .zip "
                                              "(nor a .txt in Frank's legacy format)."))
    return [b for b in bundles if b.markdown()], failed


def _unzip(name: str, data: bytes, room: int) -> Bundle:
    """The .zip's files; ValueError if they are more than `room` bytes unpacked (a small .zip
    can hold gigabytes). The size a .zip states for a file is all that is read of it."""
    out = Bundle(name)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for i in z.infolist()[:MAX_FILES]:
            path = i.filename.replace("\\", "/")
            if (i.is_dir() or "__MACOSX" in path or PurePosixPath(path).name.startswith(".")
                    or not path.lower().endswith(TEXT + LEGACY + IMAGES)):
                continue
            if i.file_size > (MAX_IMAGE if path.lower().endswith((".png", ".jpg", ".jpeg")) else MAX_UPLOAD):
                continue                    # an image too large is reported as not found
            room -= i.file_size
            if room < 0:
                raise ValueError(f"The files are larger than {MAX_UPLOAD // 2**20} MB unpacked. "
                                 "Import them in parts.")
            out.files[posixpath.normpath(path)] = z.read(i)
    return out


def _parse(bundle: Bundle, md: str, res: Result):
    """The .md's RAT: (parsed, questions as stored, {image in the file: (stored name,
    bytes)}), or None with `res.error` said."""
    if len(bundle.files[md]) > MAX_TEXT_FILE:
        res.error = f"Larger than {MAX_TEXT_FILE // 2**20} MB: too large to be a RAT."
        return None
    try:
        text = bundle.files[md].decode("utf-8")
        if md.lower().endswith(LEGACY) and is_legacy(text):
            text = convert_legacy(text)
            res.legacy = True
        got = from_markdown(text)
    except UnicodeDecodeError:
        res.error = "Not a Markdown file: it isn't UTF-8 text."
        return None
    except MarkdownError as e:
        res.error = str(e)
        return None
    res.warnings = list(got.warnings)
    stored: dict[str, tuple[str, bytes]] = {}                  # image in the file -> (stored name, bytes)
    questions = []
    for n, q in enumerate(got.questions, 1):
        out = {"id": q["id"], "where": q["where"], "stem": q["text"], "note": q["note"],
               "correct": q["correct"], "options": q["options"]}
        ref = q["image"]
        if ref:
            data = bundle.image(md, ref)
            if data and data.startswith(b"%PDF"):
                data = pdf_to_png(data)
                if data is None:
                    res.warnings.append(f"Question {n}: the PDF {ref} couldn't be read, so it is left out")
                    questions.append(out)
                    continue
            ext = image_ext(data) if data and len(data) <= MAX_IMAGE else None
            if data is None:
                res.warnings.append(f"Question {n}: the image {ref} wasn't found. Add it in the editor")
            elif ext is None:
                res.warnings.append(f"Question {n}: {ref} isn't a PNG, JPG or PDF under "
                                    f"{MAX_IMAGE // 2**20} MB, so it is left out")
            else:
                if ref not in stored:
                    stored[ref] = (f"{secrets.token_hex(8)}.{ext}", data)
                out["image"] = stored[ref][0]
        questions.append(out)
    return got, questions, stored


def _save_images(c, rat_id: str, stored: dict) -> None:
    if stored:
        folder = images_dir(c, rat_id)
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in stored.values():
            (folder / name).write_bytes(data)


def import_one(c, course, user, bundle: Bundle, md: str) -> Result:
    res = Result(f"{bundle.name} › {md}" if bundle.name else md)
    parsed = _parse(bundle, md, res)
    if parsed is None:
        return res
    got, questions, stored = parsed
    try:
        res.rat_id = create_draft(c, course, user, got.topic, questions, number=got.number, date=got.date,
                                  has_trat=got.has_trat is not False)
    except DocError as e:
        res.error = str(e)
        return res
    _save_images(c, res.rat_id, stored)
    row = c.store.rat(res.rat_id)
    if got.number and row["number"] != got.number:
        res.warnings.insert(0, f"RAT {got.number} exists already in the course: this is RAT {row['number']}")
    res.title, res.count = row["title"], len(questions)
    return res


def replace_draft(c, row, user, bundle: Bundle, md: str) -> Result:
    """The draft `row` gets the .md's questions, topic and date (what it had is gone);
    the .md's number too, if no other RAT of the course has it."""
    res = Result(f"{bundle.name} › {md}" if bundle.name else md)
    parsed = _parse(bundle, md, res)
    if parsed is None:
        return res
    got, questions, stored = parsed
    _save_images(c, row["id"], stored)
    number = row["number"]
    if got.number and got.number != number:
        if got.number in other_numbers(c, row["course_id"], row["id"]):
            res.warnings.insert(0, f"RAT {got.number} exists already in the course: this stays RAT {number}")
        else:
            number = got.number
    data = json.loads(row["data"])
    r = data.setdefault("rat", {})
    r.update(number=number, topic=got.topic, title=title_of(number, got.topic), date=got.date or None)
    irat, trat = split_lists(questions)
    r["irat"] = {**(r.get("irat") or {}), "questions": irat}
    r["trat"] = {**(r.get("trat") or {"scoring": "first_attempt"}), "questions": trat}
    data["questions"] = [{k: v for k, v in q.items() if k != "where"} for q in questions]
    c.store.save_rat(row["id"], row["course_id"], r["title"], got.date or None, data, number=number,
                     user=user["id"])
    if images_dir(c, row["id"]).is_dir():            # the images it had are gone with its questions
        kept = {name for name, _data in stored.values()}
        for f in images_dir(c, row["id"]).iterdir():
            if f.name not in kept:
                f.unlink(missing_ok=True)
    if got.has_trat is not None:
        c.store.update_rat(row["id"], has_trat=got.has_trat)
    res.rat_id, res.title, res.count = row["id"], r["title"], len(questions)
    return res


def _wanted_number(bundle: Bundle, md: str) -> tuple:
    """Files with a rat_number first, lowest first, so one without takes no number they want."""
    number = wanted_number(bundle.files[md][:4000].decode("utf-8", "replace"))
    return (number is None, number or 0, md)


@router.post("/courses/{course_id}/rats/import", response_class=HTMLResponse)
def import_rats(request: Request, course_id: str, files: list[UploadFile] = File(...)):
    """`files`: .md files and their images, and/or .zip files; every .md becomes a draft."""
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
    if full := disk_full(c.data):
        raise HTTPException(409, full)
    bundles, results = read_uploads(files)
    todo = sorted(((b, md) for b in bundles for md in b.markdown()), key=lambda t: _wanted_number(*t))
    if len(todo) > MAX_RATS:
        results.append(Result(f"{len(todo)} .md files", error=f"At most {MAX_RATS} RATs at a time. The "
                              f"first {MAX_RATS} are imported."))
        todo = todo[:MAX_RATS]
    results = [import_one(c, course, user, b, md) for b, md in todo] + results
    done = [r for r in results if r.rat_id]
    if len(results) == 1 and done and not done[0].warnings:
        return RedirectResponse(f"/rats/{done[0].rat_id}/edit", status_code=303)
    return c.templates.TemplateResponse(request, "imported.html", {
        "course": course, "results": results, "done": done}, status_code=200 if done else 422)


@router.post("/rats/{rat_id}/import", response_class=HTMLResponse)
def import_into(request: Request, rat_id: str, files: list[UploadFile] = File(...)):
    """From the editor: one .md (with its images, or in a .zip) replaces this draft's
    questions. What the draft had is lost (the editor asks first)."""
    c = ctx(request)
    view = c.rat_for(request, rat_id, need="admin")
    if view.state != "draft":
        raise HTTPException(409, "Only a draft can be replaced by an imported file")
    if full := disk_full(c.data):
        raise HTTPException(409, full)
    course = c.store.course(view.course_id)
    bundles, results = read_uploads(files)
    todo = [(b, md) for b in bundles for md in b.markdown()]
    if len(todo) > 1:
        results.append(Result(", ".join(md for _b, md in todo),
                              error="One .md at a time here: it replaces this draft. To import several, "
                                    "use Import on the course page."))
    elif todo:
        results.insert(0, replace_draft(c, c.store.rat(rat_id), require_user(request), *todo[0]))
    done = [r for r in results if r.rat_id]
    if len(results) == 1 and done and not done[0].warnings:
        return RedirectResponse(f"/rats/{rat_id}/edit", status_code=303)
    return c.templates.TemplateResponse(request, "imported.html", {
        "course": course, "results": results, "done": done, "into": rat_id}, status_code=200 if done else 422)


def _as_markdown(c, rat_id: str) -> tuple[str, list]:
    """A stored RAT as Markdown (images as figures/<name>), and its image files."""
    row = c.store.rat(rat_id)
    doc = doc_of(row, json.loads(row["data"]))
    folder = images_dir(c, rat_id)
    images = sorted({q["image"] for q in doc["questions"]
                     if q.get("image") and (folder / q["image"]).is_file()})
    md = to_markdown(doc["number"], doc["topic"], doc["date"], doc["questions"],
                     image_path=lambda name: f"figures/{name}", has_trat=doc["has_trat"])
    return md, [folder / name for name in images]


@router.get("/rats/{rat_id}/markdown")
def export_markdown(request: Request, rat_id: str):
    """The RAT as Markdown: a .md, or a .zip with the .md and figures/ when it has images."""
    c = ctx(request)
    c.rat_for(request, rat_id)
    md, images = _as_markdown(c, rat_id)
    stem = rat_id
    if not images:
        return Response(md, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.md"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{stem}.md", md)
        for path in images:
            z.write(path, f"figures/{path.name}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.zip"'})


@router.get("/courses/{course_id}/rats.zip")
def export_course(request: Request, course_id: str):
    """Every RAT of the course (drafts, printed, closed, archived), a folder each with its
    .md and figures/: a backup, and what Import on another course's page takes back, each
    RAT a draft. The scoring adjustments and the students' data are not in it."""
    c = ctx(request)
    _course, _user = c.course(request, course_id, need="admin", allow_archived=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for row in sorted(c.store.rats(course_id), key=lambda r: (r["number"] or 0, r["id"])):
            md, images = _as_markdown(c, row["id"])
            z.writestr(f"{row['id']}/{row['id']}.md", md)
            for path in images:
                z.write(path, f"{row['id']}/figures/{path.name}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{course_id}_rats.zip"'})


@router.get("/courses/{course_id}/rats/template.md")
def markdown_template(request: Request, course_id: str):
    """A RAT to fill in: the syntax in comments, two questions (named for the course's next number)."""
    c = ctx(request)
    course, _user = c.course(request, course_id, need="admin")
    number = max(other_numbers(c, course_id, ""), default=0) + 1
    name = f"{course_id}-rat{number:02d}.md"
    return Response(template(f"{course['code']} {course['semester']}"),
                    media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
