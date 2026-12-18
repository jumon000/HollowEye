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

    def keep(self, img_bgr) -> bool:
        h = phash(img_bgr)
        if self.last is not None and (h - self.last) <= self.threshold:
            self.skipped += 1
            return False
        self.last, self.kept = h, self.kept + 1
        return True
