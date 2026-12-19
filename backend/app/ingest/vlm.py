"""Frame describer. Gemini (google-genai) when GOOGLE_API_KEY + VLM_MODEL are set; otherwise a deterministic
colour/shape detector (MockVLM) that works on the synthetic demo clip. Both return the same JSON shape."""
from __future__ import annotations
import hashlib
import json
import logging
import time
from pathlib import Path

import cv2
import numpy as np

from app.config import settings
from app.zones import ACTIONS, OBJECT_TYPES

log = logging.getLogger("vlm")


class VLMError(Exception):
    """The describer failed after its retries (the streaming worker dead-letters the frame)."""
CACHE = Path(".cache/vlm")
PROMPT = ("You are the vision module of a drone security system watching a fixed property. Describe ONLY what is visible. "
          "Do not guess identities. Use the allowed vocabularies.\nReturn JSON: {\"description\": \"<one factual sentence, <= 25 words>\", "
          f"\"objects\": [{{\"type\": one of {OBJECT_TYPES}, \"subtype\": str|null, \"color\": str|null, \"make\": str|null, \"model\": str|null, "
          f"\"action\": one of {ACTIONS}|null, \"count\": int, \"confidence\": 0..1}}], \"scene\": {{\"lighting\": \"day|dusk|night\", \"notable\": str|null}}}}\n"
          "If nothing notable, return objects: [].")


def _clean(data: dict) -> dict:
    data["objects"] = [o for o in data.get("objects", []) if float(o.get("confidence", 1)) >= 0.4]
    data.setdefault("description", "")
    data.setdefault("scene", {"lighting": "night", "notable": None})
    return data


class GeminiVLM:
    name = "gemini"

    def describe(self, img_bgr, key: str) -> dict:
        f = CACHE / f"{key}.json"
        if f.exists():
            return json.loads(f.read_text())
        ok, buf = cv2.imencode(".jpg", img_bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])
        last = None
        for attempt in range(3):
            try:
                from google import genai
                from google.genai import types
                client = genai.Client(api_key=settings.google_api_key)
                resp = client.models.generate_content(
                    model=settings.vlm_model,
                    contents=[types.Part.from_bytes(data=buf.tobytes(), mime_type="image/jpeg"), PROMPT],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
                data = _clean(json.loads(resp.text))
                CACHE.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(data))
                return data
            except Exception as e:      # 429/5xx/bad JSON: back off and retry
                last = e
                time.sleep(2 ** attempt)
        log.warning("VLM failed after retries: %s", last)
        raise VLMError(f"gemini failed after retries: {last}")


class MockVLM:
    """Detects the synthetic clip's objects by colour: blue vehicle, red vehicle, white person."""
    name = "mock"

    def describe(self, img_bgr, key: str = "") -> dict:
        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
        objs, parts = [], []
        masks = {"blue": cv2.inRange(hsv, (100, 150, 120), (130, 255, 255)),
                 "red": cv2.inRange(hsv, (0, 170, 150), (8, 255, 255)) | cv2.inRange(hsv, (172, 170, 150), (180, 255, 255)),
                 "white": cv2.inRange(hsv, (0, 0, 235), (180, 25, 255))}
        for color, m in masks.items():
            cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cnts:
                area = cv2.contourArea(c)
                x, y, w, h = cv2.boundingRect(c)
                if color == "white" and 120 < area < 900 and 0.7 < w / max(h, 1) < 1.4:
                    objs.append({"type": "person", "subtype": None, "color": None, "make": None, "model": None, "action": "standing",
                                 "count": 1, "confidence": 0.85})
                    parts.append("a person standing")
                elif color in ("blue", "red") and area > 600 and w / max(h, 1) > 1.4:
                    objs.append({"type": "vehicle", "subtype": "pickup" if color == "blue" else "sedan", "color": color,
                                 "make": "Ford" if color == "blue" else None, "model": "F150" if color == "blue" else None,
                                 "action": "moving", "count": 1, "confidence": 0.9})
                    parts.append(f"a {color} {'Ford F150 truck' if color == 'blue' else 'sedan'} moving")
        desc = ("Aerial night view: " + " and ".join(parts) + ".") if parts else "Aerial night view: nothing notable."
        return {"description": desc, "objects": objs, "scene": {"lighting": "night", "notable": None}}


_CV = None


def get_vlm():
    """DETECTOR=auto (default): YOLO detector when its ONNX weights are present, else Gemini (if configured), else the mock.
    The bundled synthetic clip always uses MockVLM explicitly (its coloured rectangles are not real objects)."""
    global _CV
    mode = settings.detector
    if mode in ("auto", "yolo"):
        if Path(settings.detector_weights).exists():
            if _CV is None:                       # one network per process (loading it takes ~0.3 s and ~100 MB)
                from app.cv.describer import DroneCVDescriber
                _CV = DroneCVDescriber()
            return _CV
        if mode == "yolo":
            raise FileNotFoundError(f"DETECTOR=yolo but {settings.detector_weights} is missing")
    if mode == "mock":
        return MockVLM()
    return GeminiVLM() if (settings.google_api_key and settings.vlm_model) else MockVLM()


def image_key(img_bgr) -> str:
    return hashlib.sha1(img_bgr.tobytes()).hexdigest()


class SlowVLM:
    """Wraps a describer and adds latency, to show the streaming benefit on the bundled clip (a real VLM call takes 1-3 s)."""

    def __init__(self, inner, latency_ms: int = 800) -> None:
        self.inner, self.latency_ms, self.name = inner, latency_ms, f"{inner.name}+{latency_ms}ms"

    def describe(self, img_bgr, key: str) -> dict:
        time.sleep(self.latency_ms / 1000)
        return self.inner.describe(img_bgr, key)
