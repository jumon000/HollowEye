"""Renders a top-down 'drone view' image for a text-simulated frame, so every indexed frame has a picture.
Objects come from the frame's vlm_json; their position inside the zone cell is deterministic."""
from __future__ import annotations
import hashlib
from pathlib import Path
import cv2
import numpy as np

from app.models import Frame
from app.zones import RESTRICTED_ZONES, ZONES

W, H = 640, 360
COLORS = {"blue": (200, 90, 30), "red": (50, 50, 210), "white": (245, 245, 245), "black": (40, 40, 40), "silver": (200, 200, 200),
          "grey": (150, 150, 150), "green": (90, 160, 70), "yellow": (40, 200, 230), "orange": (40, 130, 230), "brown": (50, 80, 120), "maroon": (60, 30, 120)}
STATIC = Path(__file__).resolve().parent.parent.parent / "static" / "frames"


def _cell(zone: str) -> tuple[int, int, int, int]:
    i = ZONES.index(zone) if zone in ZONES else 0
    cols = 5                                         # 10 zones of the apartment complex -> 5 x 2 site map
    rows = (len(ZONES) + cols - 1) // cols
    cw, ch = (W - 40) // cols, (H - 90) // rows
    x, y = 20 + (i % cols) * cw, 52 + (i // cols) * ch
    return x, y, x + cw - 8, y + ch - 8


def _rng(*parts) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:8], 16))


def render_scene(frame: Frame, hour: int, hhmm: str) -> np.ndarray:
    night = hour < 6 or hour >= 20
    bg = (44, 22, 8) if night else (88, 56, 28)
    img = np.full((H, W, 3), bg, np.uint8)
    for x in range(0, W, 32):
        cv2.line(img, (x, 0), (x, H), (bg[0] + 14, bg[1] + 14, bg[2] + 12), 1)
    for y in range(0, H, 32):
        cv2.line(img, (0, y), (W, y), (bg[0] + 14, bg[1] + 14, bg[2] + 12), 1)
    for z in ZONES:
        x1, y1, x2, y2 = _cell(z)
        on = z == frame.zone
        border = (235, 241, 246) if on else ((90, 90, 170) if z in RESTRICTED_ZONES else (110, 85, 55))
        if on:
            ov = img.copy(); cv2.rectangle(ov, (x1, y1), (x2, y2), (110, 80, 40), -1); img = cv2.addWeighted(ov, 0.55, img, 0.45, 0)
        cv2.rectangle(img, (x1, y1), (x2, y2), border, 2 if on else 1)
        cv2.putText(img, z.replace("_", " ").upper(), (x1 + 6, y2 - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (235, 241, 246) if on else (160, 135, 110), 1, cv2.LINE_AA)
    x1, y1, x2, y2 = _cell(frame.zone if frame.zone in ZONES else ZONES[0])
    n = 0
    for obj in (frame.vlm_json or {}).get("objects", []) or []:
        for k in range(max(1, int(obj.get("count", 1) or 1))):
            r = _rng(frame.video_id, frame.seq, n); n += 1
            cx = int(x1 + 22 + r.random() * max(1, (x2 - x1 - 70))); cy = int(y1 + 16 + r.random() * max(1, (y2 - y1 - 44)))
            t = obj.get("type")
            if t == "vehicle":
                col = COLORS.get(str(obj.get("color") or "").lower(), (170, 170, 170))
                cv2.rectangle(img, (cx, cy), (cx + 44, cy + 20), col, -1); cv2.rectangle(img, (cx, cy), (cx + 44, cy + 20), (255, 255, 255), 1)
                cv2.rectangle(img, (cx + 28, cy + 3), (cx + 40, cy + 17), (min(col[0] + 40, 255), min(col[1] + 40, 255), min(col[2] + 40, 255)), -1)
            elif t == "person":
                alarm = obj.get("action") in ("climbing", "running")
                cv2.circle(img, (cx + 8, cy + 8), 8, (60, 60, 230) if alarm else (255, 255, 255), -1)
                cv2.circle(img, (cx + 8, cy + 8), 12, (60, 60, 230) if alarm else (230, 230, 230), 1)
            elif t == "animal":
                cv2.drawMarker(img, (cx + 8, cy + 8), (120, 200, 120), cv2.MARKER_TRIANGLE_UP, 16, 2)
            else:
                cv2.rectangle(img, (cx, cy), (cx + 14, cy + 14), (80, 160, 220), -1)
    cv2.rectangle(img, (0, 0), (W, 34), (20, 10, 4), -1)
    cv2.putText(img, f"{hhmm}  {'NIGHT' if night else 'DAY'}", (12, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 241, 246), 1, cv2.LINE_AA)
    cv2.putText(img, f"alt {frame.alt_m or '--'} m   {frame.zone.replace('_', ' ')}", (W - 230, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (190, 160, 140), 1, cv2.LINE_AA)
    return img


def save_scene(frame: Frame, hour: int, hhmm: str) -> str:
    d = STATIC / frame.video_id
    d.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(d / f"{frame.seq}.jpg"), render_scene(frame, hour, hhmm), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return f"/static/frames/{frame.video_id}/{frame.seq}.jpg"
