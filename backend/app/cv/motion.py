"""Box tracker with ego-motion compensation.

A patrolling drone's camera moves, so a parked car slides across the image between samples. We estimate the camera's
own motion between consecutive sampled frames (ORB keypoints -> RANSAC similarity transform), warp last frame's boxes
into the current frame, then associate by IoU. Whatever displacement is left after compensation is the object's own
motion, which tells "parked" from "moving" and "standing" from "walking" even while the drone flies.

Runs in the ordered consumer (it is stateful), never in the parallel describer workers."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

WORK_W = 640


@dataclass
class BoxTrack:
    tid: str
    otype: str
    subtype: Optional[str]
    box: np.ndarray            # x1,y1,x2,y2 normalised
    age: int = 0
    hits: int = 1
    speeds: list = field(default_factory=list)


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / max(ua, 1e-9)


class EgoMotionTracker:
    def __init__(self, iou_thr: float = 0.25, max_age: int = 2, moving_thr: float = 0.6, prefix: str = "B", max_jump: float = 2.5) -> None:
        self.orb = cv2.ORB_create(1500)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.prev = None                 # (keypoints, descriptors, (w, h))
        self.tracks: list[BoxTrack] = []
        self.iou_thr, self.max_age, self.moving_thr, self.prefix, self.max_jump = iou_thr, max_age, moving_thr, prefix, max_jump
        self.confirm_below = 0.4
        self.n = 0
        self.last_motion: dict = {}

    def _camera_motion(self, img: np.ndarray) -> Optional[np.ndarray]:
        """2x3 transform mapping previous-frame NORMALISED coords to current-frame normalised coords (None if unknown)."""
        h, w = img.shape[:2]
        s = WORK_W / w
        gray = cv2.cvtColor(cv2.resize(img, (WORK_W, int(h * s))), cv2.COLOR_BGR2GRAY)
        kp, des = self.orb.detectAndCompute(gray, None)
        cur = (kp, des, (gray.shape[1], gray.shape[0]))
        prev, self.prev = self.prev, cur
        if prev is None or des is None or prev[1] is None or len(kp) < 12 or len(prev[0]) < 12:
            self.last_motion = {"ok": False}
            return None
        matches = sorted(self.bf.match(prev[1], des), key=lambda m: m.distance)[:400]
        if len(matches) < 12:
            self.last_motion = {"ok": False, "matches": len(matches)}
            return None
        pw, ph = prev[2]
        cw, ch = cur[2]
        src = np.float32([[prev[0][m.queryIdx].pt[0] / pw, prev[0][m.queryIdx].pt[1] / ph] for m in matches])
        dst = np.float32([[kp[m.trainIdx].pt[0] / cw, kp[m.trainIdx].pt[1] / ch] for m in matches])
        A, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=0.01)
        n_in = int(inl.sum()) if inl is not None else 0
        if A is None or n_in < 10:
            self.last_motion = {"ok": False, "inliers": n_in}
            return None
        self.last_motion = {"ok": True, "dx": round(float(A[0, 2]), 3), "dy": round(float(A[1, 2]), 3),
                            "scale": round(float(np.hypot(A[0, 0], A[1, 0])), 3), "inliers": n_in}
        return A

    @staticmethod
    def _warp(box: np.ndarray, A: Optional[np.ndarray]) -> np.ndarray:
        if A is None:
            return box
        pts = np.array([[box[0], box[1], 1], [box[2], box[3], 1]], dtype=np.float64) @ A.T
        return np.array([pts[0, 0], pts[0, 1], pts[1, 0], pts[1, 1]])

    def update(self, img: np.ndarray, objects: list[dict]) -> dict:
        """Mutates objects: adds `box_track`, `motion` (residual displacement in box-diagonals) and a motion-based action."""
        A = self._camera_motion(img)
        for t in self.tracks:
            t.box = self._warp(t.box, A)
            t.age += 1
        free = set(range(len(self.tracks)))
        order = sorted(range(len(objects)), key=lambda i: -float(objects[i].get("confidence", 0)))
        # pass 1: IoU after compensation (slow / parked objects). pass 2: nearest centre within a few box diagonals
        # (at 1 fps a driving car can move more than its own length, so its boxes no longer overlap)
        assign: dict[int, int] = {}
        strong = [i for i in order if float(objects[i].get("confidence", 0)) >= 0.5]
        weak = [i for i in order if i not in strong]
        for tier, stage in ((strong, "iou"), (strong, "dist"), (weak, "iou"), (weak, "dist")):
            # confident detections claim tracks first (by overlap, then by distance); weak, low-light fragments only get
            # what is left, so a fragment can never steal the track of the real object next to it
            pairs = []
            for i in tier:
                o = objects[i]
                if i in assign or not o.get("bbox"):
                    continue
                b = np.array(o["bbox"], dtype=np.float64)
                diag = float(np.hypot(b[2] - b[0], b[3] - b[1]))
                jump = self.max_jump * (2.5 if o.get("type") == "person" else 1.0)   # people are small boxes that cover many diagonals per second
                for j in free:
                    t = self.tracks[j]
                    if t.otype != o.get("type") or (stage == "dist" and t.subtype != o.get("subtype")):
                        continue
                    if stage == "iou":
                        v = _iou(t.box, b)
                        if v > self.iou_thr:
                            pairs.append((v * (0.5 + float(o.get("confidence", 0.5))), i, j))
                    else:
                        dist = float(np.hypot(*((t.box[:2] + t.box[2:]) / 2 - (b[:2] + b[2:]) / 2)))
                        if dist < jump * diag:
                            pairs.append((-dist / (0.5 + float(o.get("confidence", 0.5))), i, j))
            for _, i, j in sorted(pairs, reverse=True):
                if i not in assign and j in free:
                    assign[i] = j
                    free.discard(j)
        for i in order:
            o = objects[i]
            if not o.get("bbox"):
                continue
            b = np.array(o["bbox"], dtype=np.float64)
            best = assign.get(i)
            if best is None:
                self.n += 1
                t = BoxTrack(f"{self.prefix}{self.n}", o.get("type"), o.get("subtype"), b)
                self.tracks.append(t)
                o["box_track"], o["motion"] = t.tid, None
                if float(o.get("confidence", 1)) < self.confirm_below:
                    o["tentative"] = True          # weak first sighting: shown as a box, logged only once a 2nd frame confirms it
                continue
            t = self.tracks[best]
            diag = max(float(np.hypot(b[2] - b[0], b[3] - b[1])), 1e-6)
            c_now, c_pred = (b[:2] + b[2:]) / 2, (t.box[:2] + t.box[2:]) / 2
            speed = float(np.hypot(*(c_now - c_pred)) / diag)       # residual motion in box diagonals per sample
            t.speeds = (t.speeds + [speed])[-3:]
            t.box, t.age, t.hits = b, 0, t.hits + 1
            moving = (sum(t.speeds) / len(t.speeds)) > self.moving_thr if A is not None else None
            o["box_track"], o["motion"] = t.tid, round(speed, 2)
            if A is not None:
                o["disp"] = [round(float((c_now[0] - c_pred[0]) / diag), 4), round(float((c_now[1] - c_pred[1]) / diag), 4)]
            if moving is not None and o.get("action_source") != "vlm":
                if o.get("type") == "vehicle":
                    o["action"] = "moving" if moving else "parked"
                elif o.get("type") == "person":
                    o["action"] = "moving" if moving else "standing"
        self.tracks = [t for t in self.tracks if t.age <= self.max_age]
        return {"camera": self.last_motion, "box_tracks": len(self.tracks)}
