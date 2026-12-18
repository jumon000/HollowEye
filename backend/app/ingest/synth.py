"""Renders a deterministic synthetic aerial 'patrol clip' (no real footage is bundled with the demo)."""
from __future__ import annotations
import cv2
import numpy as np

W, H, FPS = 960, 540, 10
BG, GRID, LABEL = (58, 31, 11), (84, 53, 27), (190, 160, 140)       # BGR navy palette
REGIONS = {"MAIN GATE": (30, 60, 330, 250), "DRIVEWAY": (360, 60, 640, 250), "GARAGE": (670, 60, 930, 250), "PARKING": (30, 300, 450, 500)}


def _base() -> np.ndarray:
    img = np.full((H, W, 3), BG, np.uint8)
    for x in range(0, W, 40):
        cv2.line(img, (x, 0), (x, H), GRID, 1)
    for y in range(0, H, 40):
        cv2.line(img, (0, y), (W, y), GRID, 1)
    for name, (x1, y1, x2, y2) in REGIONS.items():
        cv2.rectangle(img, (x1, y1), (x2, y2), (110, 85, 55), 2)
        cv2.putText(img, name, (x1 + 8, y1 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, LABEL, 1, cv2.LINE_AA)
    return img


def render_clip(path: str, seconds: int = 36) -> str:
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for f in range(seconds * FPS):
        t = f / FPS
        img = _base()
        if 3 <= t <= 24:                                   # a person lingers near the gate (static -> dedup candidate)
            cv2.circle(img, (140, 180), 11, (255, 255, 255), -1)
        if 8 <= t <= 20:                                   # blue truck drives across the driveway
            x = int(380 + (t - 8) / 12 * 240)
            cv2.rectangle(img, (x, 150), (x + 70, 184), (200, 70, 20), -1)
        if 26 <= t <= 33:                                  # red sedan crosses the parking area
            x = int(60 + (t - 26) / 7 * 260)
            cv2.rectangle(img, (x, 400), (x + 62, 430), (30, 30, 200), -1)
        cv2.putText(img, f"t+{t:04.1f}s", (W - 120, H - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, LABEL, 1, cv2.LINE_AA)
        out.write(img)
    out.release()
    return path
