"""Simulated pen marks, phone photos and scanner PDFs for tests."""
import io
from pathlib import Path

import cv2
import numpy as np

from yarats.layout import load_layout

DPI = 200
PX = DPI / 25.4


def p(x, y):
    return int(round(x * PX)), int(round(y * PX))


def render_page(pdf: Path, page: int, out_dir: Path | None = None) -> np.ndarray:
    """One page (1-based) of a built sheets PDF, grayscale at DPI. `out_dir` is unused
    (pages used to go through pdftoppm and a file)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        return doc[page - 1].render(scale=DPI / 72, grayscale=True).to_numpy().copy()
    finally:
        doc.close()


def fill(img, pos, k):
    cv2.circle(img, p(*load_layout().bubble(pos, k)), int(2.0 * PX), 35, -1)


def cross(img, pos, k):
    x, y = load_layout().bubble(pos, k)
    for a, b in (((-1.7, -1.7), (1.7, 1.7)), ((-1.7, 1.7), (1.7, -1.7))):
        cv2.line(img, p(x + a[0], y + a[1]), p(x + b[0], y + b[1]), 30, 4)


def dot(img, pos, k):
    """A pen dot in the bubble instead of a fill."""
    cv2.circle(img, p(*load_layout().bubble(pos, k)), int(0.4 * PX), 40, -1)


def blank_qr(img):
    x, y, s = load_layout().qr_box
    cv2.rectangle(img, p(x - 1, y - 1), p(x + s + 1, y + s + 1), 255, -1)


def phone_image(img, rng, shade=0.65, scale=0.6) -> np.ndarray:
    """Perspective, uneven light (left edge at `shade` of full brightness), blur,
    noise and low resolution (`scale` 0.55 is ~4.3 px/mm, like a video frame)."""
    h, w = img.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[80, 40], [w - 30, 110], [w - 120, h - 20], [20, h - 90]])
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=110)
    out = (out * np.tile(np.linspace(shade, 1.0, w), (h, 1))).astype(np.uint8)
    out = cv2.GaussianBlur(out, (5, 5), 0)
    out = np.clip(out + rng.normal(0, 8, out.shape), 0, 255).astype(np.uint8)
    return cv2.resize(out, None, fx=scale, fy=scale)


def phone(img, seed=1) -> bytes:
    """phone_image() as the JPEG bytes a phone would upload."""
    out = phone_image(img, np.random.default_rng(seed))
    ok, jpg = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return jpg.tobytes()


def scanner_image(img, rng, angle=0.8, shift_mm=(1.5, -1.0), upside_down=False, noise=3.0) -> np.ndarray:
    """A page as a sheet feeder scans it: slightly turned and shifted, possibly upside
    down, a little soft and noisy, evenly lit. Same size and resolution as `img`."""
    h, w = img.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle + (180 if upside_down else 0), 1.0)
    M[:, 2] += (shift_mm[0] * PX, shift_mm[1] * PX)
    out = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=245)
    out = cv2.GaussianBlur(out, (3, 3), 0)
    return np.clip(out * 0.96 + 6 + rng.normal(0, noise, out.shape), 0, 255).astype(np.uint8)


def scanner_pdf(pages, dpi=DPI, quality=80) -> bytes:
    """Grayscale pages bound into one PDF of JPEG pages, as a scanner writes it."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument.new()
    for img in pages:
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        h, w = img.shape
        pw, ph = w / dpi * 72, h / dpi * 72                    # page size in points
        image = pdfium.PdfImage.new(doc)
        image.load_jpeg(io.BytesIO(jpg.tobytes()), inline=True)
        image.set_matrix(pdfium.PdfMatrix().scale(pw, ph))
        page = doc.new_page(pw, ph)
        page.insert_obj(image)
        page.gen_content()
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def answer_sheet(img, counts, rng, change_rows=(), skip_rows=()) -> dict:
    """Fill one sheet front like a student: one bubble per row; in `change_rows` the
    student changed their mind (old bubble filled, X in the new one, its letter beside
    the row); `skip_rows` are left empty. Returns the expected reading per row
    ("A".."E", or "review" for rows the TA must see)."""
    lay = load_layout()
    expected = {}
    for pos, n in enumerate(counts, start=1):
        if pos in skip_rows:
            expected[pos] = "review"
            continue
        k = int(rng.integers(n))
        fill(img, pos, k)
        expected[pos] = "ABCDE"[k]
        if pos in change_rows:
            new = (k + 1) % n
            cross(img, pos, new)
            x, y = lay.bubble(pos, n - 1)
            cv2.putText(img, "ABCDE"[new], p(x + 4.5, y + 1.8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 30, 2)
            expected[pos] = "review"
    return expected
