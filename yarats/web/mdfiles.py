"""RATs as Markdown files (the syntax: yarats/ratmd.py, and /help/markdown).

    POST /courses/<id>/rats/import  .md files and their images, and/or .zip files of them:
                                    every .md becomes a draft
    POST /rats/<id>/import          from the editor: one .md (or .zip) replaces a draft's
                                    questions, topic and date
    GET  /rats/<id>/markdown        the RAT as .md, or as a .zip with its images
    GET  /courses/<id>/rats/template.md  an empty RAT to write in a text editor

Each .md becomes a draft like *New RAT*: its number if that is free, else the next one.
An image is looked for by its path from the .md (`![](images/fig.png)` next to it in the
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

from ..ratmd import MarkdownError, from_markdown, split_title, template, title_of, to_markdown
from .auth import csrf_protect, require_user
from .context import ctx
from .ratdoc import MAX_IMAGE, create_draft, doc_of, image_ext, images_dir, other_numbers

router = APIRouter(dependencies=[Depends(csrf_protect)])
MAX_UPLOAD = 60 * 1024 * 1024          # all the files of one import together
MAX_FILES = 300
MAX_RATS = 30
TEXT = (".md", ".markdown")
IMAGES = (".png", ".jpg", ".jpeg")


@dataclass
class Bundle:
    """Files that came together: one .zip, or the loose files of the upload.
    `files`: {path: bytes} (a loose file's path is its name)."""
    name: str
    files: dict[str, bytes] = field(default_factory=dict)

    def markdown(self) -> list[str]:
        return sorted(p for p in self.files if p.lower().endswith(TEXT))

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


def read_uploads(uploads: list[UploadFile]) -> tuple[list[Bundle], list[Result]]:
    """The uploads as bundles, and the files that couldn't be read at all."""
    loose, bundles, failed, total = Bundle(""), [], [], 0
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
                bundles.append(_unzip(name, data))
            except (zipfile.BadZipFile, ValueError) as e:
                failed.append(Result(name, error=str(e) or "The .zip couldn't be read."))
        elif name.lower().endswith(TEXT + IMAGES + (".txt",)):
            loose.files[name] = data
        else:
            failed.append(Result(name, error="Not a .md, .zip or image file."))
    if loose.files:
        if not loose.markdown():
            if not bundles:
                failed.append(Result(", ".join(loose.files), error="No .md file: choose it together with "
                                     "its images, or import a .zip with both."))
        else:
            bundles.insert(0, loose)
    for b in bundles:
        if b.name and not b.markdown():
            failed.append(Result(b.name, error="No .md file in the .zip."))
    return [b for b in bundles if b.markdown()], failed


def _unzip(name: str, data: bytes) -> Bundle:
    out = Bundle(name)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for i in z.infolist()[:MAX_FILES]:
            path = i.filename.replace("\\", "/")
            if (i.is_dir() or "__MACOSX" in path or PurePosixPath(path).name.startswith(".")
                    or not path.lower().endswith(TEXT + IMAGES)):
                continue
            if i.file_size > (MAX_IMAGE if path.lower().endswith(IMAGES) else MAX_UPLOAD):
                continue                    # an image too large is reported as not found
            out.files[posixpath.normpath(path)] = z.read(i)
    return out


def _parse(bundle: Bundle, md: str, res: Result):
    """The .md's RAT: (parsed, questions as stored, {image in the file: (stored name,
    bytes)}), or None with `res.error` said."""
    try:
        got = from_markdown(bundle.files[md].decode("utf-8"))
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
        out = {"id": q["id"], "stem": q["text"], "note": q["note"], "correct": q["correct"],
               "options": q["options"]}
        ref = q["image"]
        if ref:
            data = bundle.image(md, ref)
            ext = image_ext(data) if data and len(data) <= MAX_IMAGE else None
            if data is None:
                res.warnings.append(f"Question {n}: the image {ref} wasn't found. Add it in the editor")
            elif ext is None:
                res.warnings.append(f"Question {n}: {ref} isn't a PNG or JPG under {MAX_IMAGE // 2**20} MB, "
                                    "so it is left out")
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
    res.rat_id = create_draft(c, course, user, got.topic, questions, number=got.number, date=got.date)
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
    r["irat"] = {**(r.get("irat") or {}), "questions": [q["id"] for q in questions]}
    data["questions"] = questions
    c.store.save_rat(row["id"], row["course_id"], r["title"], got.date or None, data, number=number,
                     user=user["id"])
    res.rat_id, res.title, res.count = row["id"], r["title"], len(questions)
    return res


def _wanted_number(bundle: Bundle, md: str) -> tuple:
    """Files with a number in their title first, lowest first, so one without takes no number they want."""
    first = next((line for line in bundle.files[md][:2000].decode("utf-8", "replace").splitlines()
                  if line.startswith("# ")), "")
    number = split_title(first[2:])[0]
    return (number is None, number or 0, md)


@router.post("/courses/{course_id}/rats/import", response_class=HTMLResponse)
def import_rats(request: Request, course_id: str, files: list[UploadFile] = File(...)):
    """`files`: .md files and their images, and/or .zip files; every .md becomes a draft."""
    c = ctx(request)
    course, user = c.course(request, course_id, need="admin")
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


@router.get("/rats/{rat_id}/markdown")
def export_markdown(request: Request, rat_id: str):
    """The RAT as Markdown: a .md, or a .zip with the .md and images/ when it has images."""
    c = ctx(request)
    c.rat_for(request, rat_id)
    row = c.store.rat(rat_id)
    doc = doc_of(row, json.loads(row["data"]))
    folder = images_dir(c, rat_id)
    images = sorted({q["image"] for q in doc["questions"]
                     if q.get("image") and (folder / q["image"]).is_file()})
    md = to_markdown(doc["number"], doc["topic"], doc["date"], doc["questions"],
                     image_path=lambda name: f"images/{name}")
    stem = rat_id
    if not images:
        return Response(md, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.md"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{stem}.md", md)
        for name in images:
            z.write(folder / name, f"images/{name}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.zip"'})


@router.get("/courses/{course_id}/rats/template.md")
def markdown_template(request: Request, course_id: str):
    """A RAT to fill in: the course's next number, the syntax in comments, two questions."""
    c = ctx(request)
    course, _user = c.course(request, course_id, need="admin")
    number = max(other_numbers(c, course_id, ""), default=0) + 1
    name = f"{course_id}-rat{number:02d}.md"
    return Response(template(number, f"{course['code']} {course['semester']}"),
                    media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
