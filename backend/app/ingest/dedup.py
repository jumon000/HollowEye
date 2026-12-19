from __future__ import annotations
import cv2
import imagehash
from PIL import Image


def phash(img_bgr) -> imagehash.ImageHash:
    return imagehash.phash(Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)))


class Deduper:
    """Skip a frame only if it is a near-duplicate of the LAST KEPT frame on BOTH tests:
      1. global: perceptual-hash Hamming distance <= `threshold` (the scene as a whole did not change), and
      2. local:  no 1/16-of-a-side block changed by more than `local_threshold` grey levels.
    Test 2 exists because a security camera is mostly static: a person walking across the gate changes a few percent of
    the pixels, which pHash ignores, but that person is exactly what must not be dropped."""

    def __init__(self, threshold: int = 6, local_threshold: float | None = None) -> None:
        from app.config import settings
        self.threshold, self.last, self.kept, self.skipped = threshold, None, 0, 0
        self.local_threshold = settings.dedup_local if local_threshold is None else local_threshold
        self.last_small = None

    def _small(self, img_bgr):
        return cv2.resize(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype("float32")

    def local_change(self, small) -> float:
        if self.last_small is None:
            return 255.0
        d = cv2.resize(abs(small - self.last_small), (16, 9), interpolation=cv2.INTER_AREA)   # per-block mean change
        return float(d.max())

    def keep_hash(self, img_bgr) -> tuple[bool, str]:
        """(keep?, phash hex) - the hash doubles as the VLM cache key."""
        h = phash(img_bgr)
        small = self._small(img_bgr)
        same_global = self.last is not None and (h - self.last) <= self.threshold
        same_local = self.local_threshold <= 0 or self.local_change(small) < self.local_threshold
        if same_global and same_local:
            self.skipped += 1
            return False, str(h)
        self.last, self.last_small, self.kept = h, small, self.kept + 1
        return True, str(h)

    def keep(self, img_bgr) -> bool:
        return self.keep_hash(img_bgr)[0]


class MotionGate:
    """Optional second filter: drop a frame whose mean pixel change since the last PASSED frame is below `threshold` (0 = off)."""

    def __init__(self, threshold: float = 0.0) -> None:
        self.threshold, self.prev, self.dropped = threshold, None, 0

    def moved(self, img_bgr) -> bool:
        if not self.threshold:
            return True
        g = cv2.resize(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), (64, 36)).astype("float32")
        if self.prev is not None and float(abs(g - self.prev).mean()) < self.threshold:
            self.dropped += 1
            return False
        self.prev = g
        return True
