"""Simulated pen marks and phone photos for tests."""
import subprocess
from pathlib import Path

import cv2
import numpy as np

from yarats.layout import load_layout

DPI = 200
PX = DPI / 25.4


def p(x, y):
    return int(round(x * PX)), int(round(y * PX))


def render_page(pdf: Path, page: int, out_dir: Path) -> np.ndarray:
    stem = out_dir / f"pg{page}"
    subprocess.run(["pdftoppm", "-r", str(DPI), "-f", str(page), "-l", str(page), "-gray",
                    "-png", "-singlefile", str(pdf), str(stem)], check=True)
    return cv2.imread(str(stem) + ".png", cv2.IMREAD_GRAYSCALE)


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
