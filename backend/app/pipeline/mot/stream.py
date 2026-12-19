"""The tracking stream: consecutive frames -> detector -> tracker, independent of the VLM sampler's dedup.
Movement is accumulated between the frames the slower stream keeps, then merged onto that stream's objects."""
from __future__ import annotations
from datetime import datetime

from app.pipeline.mot.class_map import map_class
from app.pipeline.mot.tracker import MultiObjectTracker


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter, 1e-9)


class TrackingStream:
    """`detect(img)` -> [{type, subtype, bbox (normalised), confidence}]. One per job/session."""

    def __init__(self, detect, tracker: MultiObjectTracker) -> None:
        self.detect, self.tracker = detect, tracker
        self.moved: dict[str, list[float]] = {}
        self.latest: list = []
        self.ids: set[str] = set()
        self.frames = 0

    def feed(self, img, ts: datetime) -> None:
        self.latest = self.tracker.update(img, self.detect(img), ts)
        self.frames += 1
        for o in self.latest:
            self.ids.add(o.tracker_id)
            if o.disp is not None:
                m = self.moved.setdefault(o.tracker_id, [0.0, 0.0])
                m[0] += o.disp[0]
                m[1] += o.disp[1]

    def take(self) -> list[dict]:
        """Current tracks plus movement since the previous take()."""
        out = [{"tracker_id": o.tracker_id, "type": o.object_type, "subtype": o.subtype, "bbox": o.bbox, "confidence": o.confidence,
                "disp": [round(v, 4) for v in self.moved[o.tracker_id]] if o.tracker_id in self.moved else None} for o in self.latest]
        self.moved = {}
        return out


def merge_tracks(intent: dict, tracks: list[dict]) -> dict:
    """Give the describer's objects the tracker's ids and movement (matched by box overlap; labels stay as described)."""
    used: set[str] = set()
    objs = intent.get("objects") or []
    for o in objs:
        o.pop("box_track", None)
        if not o.get("bbox"):
            continue
        best = max((t for t in tracks if t["type"] == o.get("type") and t["tracker_id"] not in used),
                   key=lambda t: _iou(t["bbox"], o["bbox"]), default=None)
        if best is None or _iou(best["bbox"], o["bbox"]) < 0.3:
            continue
        used.add(best["tracker_id"])
        o["box_track"], o["disp"] = best["tracker_id"], best["disp"]
        o.pop("tentative", None)
        if best["disp"] is not None and o.get("action_source") != "vlm" and o.get("type") in ("person", "vehicle"):
            moving = (best["disp"][0] ** 2 + best["disp"][1] ** 2) ** 0.5 > 0.6
            o["action"] = "moving" if moving else ("parked" if o["type"] == "vehicle" else "standing")
    return intent
