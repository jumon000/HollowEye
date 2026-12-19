"""YOLO11 object detector run through OpenCV DNN (no torch at runtime), with SAHI-style tiled inference.

Why tiles: from 30-60 m altitude a person is ~15-30 px tall in a 1080p frame. Letterboxing the whole frame to 640 px
shrinks that to ~10 px, below what a COCO-trained detector finds reliably. So we also run the detector on overlapping
640 px tiles at native resolution and merge everything with class-aware NMS + a containment filter (fragments of one
object split across a tile edge are dropped in favour of the larger box)."""
from __future__ import annotations
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

# COCO class id -> (our object type, subtype). Anything not listed is ignored (benches, kites, ...).
COCO_MAP: dict[int, tuple[str, str | None]] = {
    0: ("person", None),
    1: ("vehicle", "bicycle"), 2: ("vehicle", "car"), 3: ("vehicle", "motorcycle"), 5: ("vehicle", "bus"),
    7: ("vehicle", "truck"), 8: ("vehicle", "boat"),
    14: ("animal", "bird"), 15: ("animal", "cat"), 16: ("animal", "dog"), 17: ("animal", "horse"),
    18: ("animal", "sheep"), 19: ("animal", "cow"),
    24: ("package", "backpack"), 26: ("package", "handbag"), 28: ("package", "suitcase"),
}
COCO_NAMES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck", 8: "boat", 14: "bird", 15: "cat",
              16: "dog", 17: "horse", 18: "sheep", 19: "cow", 24: "backpack", 26: "handbag", 28: "suitcase"}


@dataclass
class Det:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls: int

    @property
    def area(self) -> float:
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)


def iou(a: Det, b: Det) -> float:
    ix = max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1))
    iy = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    inter = ix * iy
    return inter / max(a.area + b.area - inter, 1e-6)


def ios(small: Det, big: Det) -> float:
    """Intersection over the SMALLER box: ~1 when `small` sits inside `big`."""
    ix = max(0.0, min(small.x2, big.x2) - max(small.x1, big.x1))
    iy = max(0.0, min(small.y2, big.y2) - max(small.y1, big.y1))
    return ix * iy / max(min(small.area, big.area), 1e-6)


def merge(dets: list[Det], iou_thr: float = 0.5, contain_thr: float = 0.8) -> list[Det]:
    """Class-aware greedy NMS, then drop same-class boxes mostly contained in a kept, higher-scoring box."""
    kept: list[Det] = []
    for d in sorted(dets, key=lambda d: -d.conf):
        clash = [k for k in kept if k.cls == d.cls and (iou(k, d) > iou_thr or ios(d, k) > contain_thr)]
        if not clash:
            kept.append(d)
            continue
        # a tile cuts an object in half -> the half can score higher than the whole. Prefer the larger box when it
        # swallows the kept fragment(s) and is still reasonably confident.
        if all(d.area > 1.3 * k.area and ios(k, d) > contain_thr and d.conf >= 0.6 * k.conf for k in clash):
            kept = [k for k in kept if k not in clash] + [d]
    # weak fragments: a low-confidence box half inside a confident box of the same class is a piece of that object
    return [d for d in kept if not (d.conf < 0.4 and any(k is not d and k.cls == d.cls and k.conf >= 2 * d.conf and ios(d, k) > 0.4
                                                          for k in kept))]


def tile_grid(w: int, h: int, tile: int, overlap: float) -> list[tuple[int, int, int, int]]:
    step = max(1, int(tile * (1 - overlap)))
    xs = list(range(0, max(w - tile, 0) + 1, step)) or [0]
    ys = list(range(0, max(h - tile, 0) + 1, step)) or [0]
    if xs[-1] + tile < w:
        xs.append(w - tile)
    if ys[-1] + tile < h:
        ys.append(h - tile)
    return [(x, y, min(x + tile, w), min(y + tile, h)) for y in ys for x in xs]


class YoloONNX:
    """Ultralytics YOLO11 exported to ONNX (opset 12, static 640x640). Output: (1, 84, N) = 4 box + 80 class scores."""

    def __init__(self, weights: str, imgsz: int = 640, conf: float = 0.25, iou_thr: float = 0.5) -> None:
        if not Path(weights).exists():
            raise FileNotFoundError(f"detector weights not found: {weights}")
        self.net = cv2.dnn.readNetFromONNX(weights)
        self.imgsz, self.conf, self.iou_thr = imgsz, conf, iou_thr
        self.name = Path(weights).stem
        self.lock = threading.Lock()                 # cv2.dnn.Net is not thread-safe; VLM workers call us from threads

    def infer(self, img: np.ndarray, ox: int = 0, oy: int = 0) -> list[Det]:
        h, w = img.shape[:2]
        s = self.imgsz
        r = min(s / h, s / w)
        nw, nh = int(round(w * r)), int(round(h * r))
        left, top = (s - nw) // 2, (s - nh) // 2
        canvas = np.full((s, s, 3), 114, dtype=np.uint8)
        canvas[top:top + nh, left:left + nw] = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(canvas, 1 / 255.0, (s, s), swapRB=True, crop=False)
        with self.lock:
            self.net.setInput(blob)
            out = self.net.forward()
        pred = out[0].T                                # (N, 84)
        scores = pred[:, 4:]
        cls = scores.argmax(1)
        conf = scores[np.arange(len(cls)), cls]
        m = (conf >= self.conf) & np.isin(cls, list(COCO_MAP))
        if not m.any():
            return []
        pred, cls, conf = pred[m], cls[m], conf[m]
        cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        x1 = (cx - bw / 2 - left) / r + ox
        y1 = (cy - bh / 2 - top) / r + oy
        x2 = (cx + bw / 2 - left) / r + ox
        y2 = (cy + bh / 2 - top) / r + oy
        boxes = np.stack([x1, y1, x2 - x1, y2 - y1], 1).tolist()
        idx = cv2.dnn.NMSBoxesBatched(boxes, conf.tolist(), cls.tolist(), self.conf, self.iou_thr)
        idx = np.array(idx).reshape(-1)
        return [Det(float(x1[i]), float(y1[i]), float(x2[i]), float(y2[i]), float(conf[i]), int(cls[i])) for i in idx]


class TiledDetector:
    """Full-frame pass (large/near objects) + overlapping native-resolution tiles (small/far objects), merged."""

    def __init__(self, model: YoloONNX, tiles: str = "auto", tile: int = 640, overlap: float = 0.25, min_side: int = 6) -> None:
        self.model, self.tiles, self.tile, self.overlap, self.min_side = model, tiles, tile, overlap, min_side
        self.last_stats: dict = {}

    def use_tiles(self, w: int, h: int) -> bool:
        if self.tiles == "on":
            return True
        if self.tiles == "off":
            return False
        return max(w, h) >= 1.5 * self.tile            # auto: only worth it when the frame is much bigger than the model input

    def detect(self, img: np.ndarray) -> list[Det]:
        t0 = time.perf_counter()
        h, w = img.shape[:2]
        dets = self.model.infer(img)
        grid = tile_grid(w, h, self.tile, self.overlap) if self.use_tiles(w, h) else []
        for (x1, y1, x2, y2) in grid:
            dets += self.model.infer(img[y1:y2, x1:x2], x1, y1)
        raw = len(dets)
        for d in dets:                                  # clip to frame
            d.x1, d.y1, d.x2, d.y2 = max(0.0, d.x1), max(0.0, d.y1), min(float(w), d.x2), min(float(h), d.y2)
        dets = [d for d in merge(dets) if (d.x2 - d.x1) >= self.min_side and (d.y2 - d.y1) >= self.min_side]
        self.last_stats = {"passes": 1 + len(grid), "raw": raw, "kept": len(dets), "ms": round(1000 * (time.perf_counter() - t0), 1)}
        return dets
