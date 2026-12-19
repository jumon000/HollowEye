"""MOT adapter. Two backends behind one interface:
  botsort   - Ultralytics BoT-SORT (needs `ultralytics` + torch; used for offline processing)
  egomotion - app/cv/motion.py: camera-motion-compensated IoU tracker on OpenCV only (the 512 MB server)
One instance per job/session, fed exactly one frame at a time in chronological order. Never shared between jobs."""
from __future__ import annotations
import logging
from datetime import datetime
from types import SimpleNamespace
from typing import Optional

import numpy as np

from app.config import settings
from app.cv.motion import EgoMotionTracker
from app.pipeline.mot.models import TrackObservation, TrackSnapshot

log = logging.getLogger("mot")


class MultiObjectTracker:
    """detections: [{type, subtype, bbox (normalised), confidence}] for ONE frame."""
    backend = "base"

    def __init__(self, camera_id: str = "drone-1", session_id: str = "session", lost_grace_s: Optional[float] = None) -> None:
        self.camera_id, self.session_id = camera_id, session_id
        self.grace = settings.track_lost_grace_s if lost_grace_s is None else lost_grace_s
        self.tracks: dict[str, TrackSnapshot] = {}
        self.last_ts: Optional[datetime] = None
        self.seq = 0
        self.rejected = 0

    def _associate(self, img: np.ndarray, detections: list[dict]) -> list[dict]:
        raise NotImplementedError

    def update(self, img: np.ndarray, detections: list[dict], ts: datetime) -> list[TrackObservation]:
        if self.last_ts is not None and ts <= self.last_ts:          # duplicate / out of order: state never moves back
            self.rejected += 1
            log.warning("tracking frame at %s is not newer than %s: rejected", ts, self.last_ts)
            return []
        self.last_ts = ts
        out = []
        for d in self._associate(img, detections):
            b = d["bbox"]
            o = TrackObservation(camera_id=self.camera_id, tracking_session_id=self.session_id, tracker_id=str(d["id"]),
                                 object_type=d["type"], subtype=d.get("subtype"), bbox=[round(float(v), 5) for v in b],
                                 center=[round((b[0] + b[2]) / 2, 5), round((b[1] + b[3]) / 2, 5)],
                                 confidence=float(d.get("confidence", 1.0)), ts=ts, frame_seq=self.seq, disp=d.get("disp"))
            out.append(o)
            s = self.tracks.get(o.track_key)
            if s is None:
                self.tracks[o.track_key] = TrackSnapshot(track_key=o.track_key, tracker_id=o.tracker_id, object_type=o.object_type,
                                                         subtype=o.subtype, first_seen=ts, last_seen=ts)
            else:
                s.last_seen, s.observations, s.status = ts, s.observations + 1, "active"
        for s in self.tracks.values():                               # lost-track policy
            gap = (ts - s.last_seen).total_seconds()
            if gap > 0 and s.status != "expired":
                s.status = "expired" if gap > self.grace else "lost"
        self.seq += 1
        return out

    def active_tracks(self) -> list[TrackSnapshot]:
        return [s for s in self.tracks.values() if s.status != "expired"]

    def reset(self) -> None:
        self.tracks, self.last_ts, self.seq, self.rejected = {}, None, 0, 0


class EgoMotionBackend(MultiObjectTracker):
    backend = "egomotion"

    def __init__(self, *a, **kw) -> None:
        super().__init__(*a, **kw)
        self.inner = EgoMotionTracker(prefix="T")

    def _associate(self, img, detections):
        objs = [dict(d) for d in detections]
        self.inner.update(img, objs)
        return [{**o, "id": o["box_track"]} for o in objs if o.get("box_track")]

    def reset(self) -> None:
        super().reset()
        self.inner = EgoMotionTracker(prefix="T")


class _Dets(SimpleNamespace):
    """The slice of an ultralytics Boxes object that BYTETracker/BOTSORT read."""

    def __len__(self):
        return len(self.conf)

    def __getitem__(self, i):
        return _Dets(conf=self.conf[i], cls=self.cls[i], xywh=self.xywh[i], xyxy=self.xyxy[i])


class BotSortBackend(MultiObjectTracker):
    backend = "botsort"
    KINDS = ["person", "vehicle", "animal", "package"]

    def __init__(self, *a, **kw) -> None:
        super().__init__(*a, **kw)
        from ultralytics.trackers.bot_sort import BOTSORT          # raises ImportError when not installed
        self._cls = BOTSORT
        self.cam = EgoMotionTracker()                              # used only for its camera-motion estimate (for `disp`)
        self.prev: dict[int, np.ndarray] = {}
        self._make()

    def _make(self) -> None:
        c = settings.tracking_confidence
        self.inner = self._cls(SimpleNamespace(tracker_type="botsort", track_high_thresh=c, track_low_thresh=0.1, new_track_thresh=c,
                                               track_buffer=30, match_thresh=0.8, fuse_score=True, gmc_method="sparseOptFlow",
                                               proximity_thresh=0.5, appearance_thresh=0.8, with_reid=False, model="auto"))

    def _associate(self, img, detections):
        h, w = img.shape[:2]
        dets = [d for d in detections if d.get("bbox") and d.get("type") in self.KINDS]
        xyxy = np.array([[d["bbox"][0] * w, d["bbox"][1] * h, d["bbox"][2] * w, d["bbox"][3] * h] for d in dets], np.float32).reshape(-1, 4)
        xywh = np.stack([(xyxy[:, 0] + xyxy[:, 2]) / 2, (xyxy[:, 1] + xyxy[:, 3]) / 2, xyxy[:, 2] - xyxy[:, 0], xyxy[:, 3] - xyxy[:, 1]], 1)
        res = _Dets(conf=np.array([d.get("confidence", 1.0) for d in dets], np.float32),
                    cls=np.array([self.KINDS.index(d["type"]) for d in dets], np.float32), xywh=xywh, xyxy=xyxy)
        A = self.cam._camera_motion(img)
        out = []
        for row in self.inner.update(res, img):                    # [x1,y1,x2,y2,track_id,score,cls,det_index]
            tid, idx = int(row[4]), int(row[-1])
            d = dets[idx]
            b = np.array(d["bbox"], np.float64)
            disp = None
            if tid in self.prev and A is not None:
                pred = EgoMotionTracker._warp(self.prev[tid], A)
                diag = max(float(np.hypot(b[2] - b[0], b[3] - b[1])), 1e-6)
                disp = [round(float(((b[0] + b[2]) - (pred[0] + pred[2])) / 2 / diag), 4),
                        round(float(((b[1] + b[3]) - (pred[1] + pred[3])) / 2 / diag), 4)]
            self.prev[tid] = b
            out.append({**d, "id": f"T{tid}", "disp": disp})
        return out

    def reset(self) -> None:
        super().reset()
        self.prev = {}
        self.cam = EgoMotionTracker()
        self._make()


def make_tracker(backend: Optional[str] = None, **kw) -> MultiObjectTracker:
    backend = backend or settings.tracker_backend
    if backend == "botsort":
        try:
            return BotSortBackend(**kw)
        except ImportError:
            log.warning("ultralytics is not installed: falling back to the egomotion tracker")
    return EgoMotionBackend(**kw)
