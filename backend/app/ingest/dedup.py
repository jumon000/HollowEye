from __future__ import annotations
import cv2
import imagehash
from PIL import Image


def phash(img_bgr) -> imagehash.ImageHash:
    return imagehash.phash(Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)))


class Deduper:
    """Skip a frame if its perceptual hash is within `threshold` Hamming distance of the LAST KEPT frame."""

    def __init__(self, threshold: int = 6) -> None:
        self.threshold, self.last, self.kept, self.skipped = threshold, None, 0, 0

    def keep_hash(self, img_bgr) -> tuple[bool, str]:
        """(keep?, phash hex) - the hash doubles as the VLM cache key."""
        h = phash(img_bgr)
        if self.last is not None and (h - self.last) <= self.threshold:
            self.skipped += 1
            return False, str(h)
        self.last, self.kept = h, self.kept + 1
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
