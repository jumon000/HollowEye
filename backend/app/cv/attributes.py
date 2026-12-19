"""Cheap per-box attributes from pixels: dominant colour and scene lighting (HSV voting, no model)."""
from __future__ import annotations
import cv2
import numpy as np

NAMES = ["black", "white", "silver", "grey", "red", "orange", "brown", "yellow", "green", "blue", "purple"]


def _labels(hsv: np.ndarray) -> np.ndarray:
    h, s, v = hsv[..., 0].astype(np.int16), hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    lab = np.full(h.shape, -1, np.int8)
    dark = v < 50
    achrom = (~dark) & (s < 60)              # painted white/silver cars pick up a blue sky tint: keep them achromatic
    lab[dark] = 0
    lab[achrom & (v >= 175)] = 1
    lab[achrom & (v >= 115) & (v < 175)] = 2
    lab[achrom & (v < 115)] = 3
    chrom = (~dark) & (~achrom)
    hue_bins = [((h < 8) | (h >= 170), 4), ((h >= 8) & (h < 20) & (v >= 150), 5), ((h >= 8) & (h < 20) & (v < 150), 6),
                ((h >= 20) & (h < 33), 7), ((h >= 33) & (h < 85), 8), ((h >= 85) & (h < 130), 9), ((h >= 130) & (h < 170), 10)]
    for m, k in hue_bins:
        lab[chrom & m] = k
    return lab


def dominant_color(img: np.ndarray, box: tuple[float, float, float, float], min_share: float = 0.35) -> tuple[str | None, float]:
    """Vote over the inner 60% of the box (edges are road/grass). Returns (name, share) or (None, share) if no clear winner."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    cx1, cy1 = int(x1 + 0.2 * w), int(y1 + 0.2 * h)
    cx2, cy2 = int(x2 - 0.2 * w), int(y2 - 0.2 * h)
    crop = img[max(cy1, 0):max(cy2, cy1 + 1), max(cx1, 0):max(cx2, cx1 + 1)]
    if crop.size < 12:
        return None, 0.0
    lab = _labels(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)).ravel()
    lab = lab[lab >= 0]
    if lab.size == 0:
        return None, 0.0
    counts = np.bincount(lab, minlength=len(NAMES))
    k = int(counts.argmax())
    share = float(counts[k] / lab.size)
    return (NAMES[k] if share >= min_share else None), round(share, 2)


def lighting(img: np.ndarray) -> str:
    v = float(cv2.cvtColor(cv2.resize(img, (160, 90)), cv2.COLOR_BGR2HSV)[..., 2].mean())
    return "night" if v < 60 else "dusk" if v < 105 else "day"


def is_monochrome(img: np.ndarray) -> bool:
    """Infrared / black-and-white footage: almost no saturation anywhere."""
    small = cv2.resize(img, (160, 90)).astype(np.int16)      # HSV saturation is noisy on dark pixels: use channel spread
    b, g, r = small[..., 0], small[..., 1], small[..., 2]
    return float(np.abs(b - g).mean() + np.abs(g - r).mean()) < 7.0
