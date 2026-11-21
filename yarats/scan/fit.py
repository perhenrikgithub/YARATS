"""Find the sheet in the photo: frame markers -> homography -> flat, evenly lit image.

The flat image has PX_PER_MM pixels per mm and the page's top-left corner at (0, 0),
so a position from the layout (mm) maps straight to a pixel.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..layout import MARKER_IDS, Layout
from .result import ScanError

PX_PER_MM = 10                    # resolution of the flattened image


@dataclass
class Fit:
    flat: np.ndarray              # flattened, light-corrected scan block (uint8)
    markers: int                  # how many of the four markers were found
    H: np.ndarray                 # homography photo px -> flat px
    corr: dict                    # marker id -> (photo corners, flat corners)


def flatten(gray: np.ndarray, lay: Layout) -> Fit:
    """Find the markers, map the scan block to a flat image and even out the light."""
    det = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50))
    corners, ids, _ = det.detectMarkers(gray)
    src, dst, found, corr = [], [], set(), {}
    for c, i in zip(corners, ids.flatten() if ids is not None else []):
        if int(i) not in MARKER_IDS or int(i) in found:
            continue
        found.add(int(i))
        left, top, size = lay.marker_box(MARKER_IDS[int(i)])
        corr[int(i)] = ([], [])
        for (u, v), (dx, dy) in zip(c[0], [(0, 0), (size, 0), (size, size), (0, size)]):
            src.append((u, v))
            dst.append(((left + dx) * PX_PER_MM, (top + dy) * PX_PER_MM))
            corr[int(i)][0].append(src[-1])
            corr[int(i)][1].append(dst[-1])
    if len(found) < 3:
        raise ScanError(f"found {len(found)} of 4 corner markers",
                        "Get all four black corner squares in the photo, sheet flat, good light.",
                        markers=len(found))
    H, _ = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, 5.0)
    w = int((lay.mkR + lay.mk + 2) * PX_PER_MM)
    h = int((lay.mkB + lay.mk + 2) * PX_PER_MM)
    flat = cv2.warpPerspective(gray, H, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    # even out shadows and uneven light: estimate the paper's brightness with a
    # closing that removes the (small, dark) print and marks, then divide by it
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11 * PX_PER_MM + 1,) * 2)
    paper = cv2.GaussianBlur(cv2.morphologyEx(flat, cv2.MORPH_CLOSE, k), (0, 0), 3 * PX_PER_MM)
    flat = np.clip(flat.astype(float) / np.maximum(paper, 1) * 255, 0, 255).astype(np.uint8)
    return Fit(cv2.normalize(flat, None, 0, 255, cv2.NORM_MINMAX), len(found), H, corr)


def alternative_maps(fit: Fit) -> list[np.ndarray]:
    """With all four markers found: for each set of three, a map from flat px
    (as that fit would place it) to flat px of the main fit. Bubbles sampled
    through these maps show what the reading would be with a slightly
    different idea of where the sheet is."""
    if len(fit.corr) < 4:
        return []
    maps = []
    for drop in fit.corr:
        keep = [fit.corr[i] for i in fit.corr if i != drop]
        src = np.float32([p for s, _ in keep for p in s])
        dst = np.float32([p for _, d in keep for p in d])
        Hs, _ = cv2.findHomography(src, dst, 0)
        if Hs is not None:
            maps.append(fit.H @ np.linalg.inv(Hs))
    return maps


def map_mm(M: np.ndarray, x_mm: float, y_mm: float) -> tuple[float, float]:
    """A layout position (mm) moved through one of alternative_maps()."""
    v = M @ np.array([x_mm * PX_PER_MM, y_mm * PX_PER_MM, 1.0])
    return v[0] / v[2] / PX_PER_MM, v[1] / v[2] / PX_PER_MM
