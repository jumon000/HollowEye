from __future__ import annotations
import cv2


def sample_frames(path: str, fps: float = 1.0, max_width: int = 960):
    """Yield (sample_index, bgr_image) at `fps`, resized to <= max_width."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError(f"cannot open video {path}")
    native = cap.get(cv2.CAP_PROP_FPS) or 10.0
    stride = max(1, round(native / fps))
    i = idx = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        if i % stride == 0:
            h, w = img.shape[:2]
            if w > max_width:
                img = cv2.resize(img, (max_width, int(h * max_width / w)))
            yield idx, img
            idx += 1
        i += 1
    cap.release()
