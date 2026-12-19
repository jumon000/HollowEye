"""DroneCVDescriber: the 'heavy' frame describer.

  frame ─► YOLO11 (full frame + tiles, OpenCV DNN) ─► boxes ─► colour (HSV vote) ─► [optional] VLM set-of-marks labelling
        ─► same JSON shape as the old describer: {description, objects[{type, subtype, color, make, model, action, bbox, ...}], scene}

Set-of-marks: the frame is sent to the VLM with numbered boxes drawn on it, and the model is asked about each NUMBER
(keep/reject, colour, make, model, action). The detector decides WHERE things are (cheap, deterministic, never invents an
object), the VLM only adds WHAT they are (and vetoes false positives). Stateless, so it is safe in parallel workers."""
from __future__ import annotations
import logging
from collections import Counter
from typing import Optional

import cv2
import numpy as np

from app.config import settings
from app.cv.attributes import dominant_color, is_monochrome, lighting
from app.cv.detector import COCO_MAP, COCO_NAMES, TiledDetector, YoloONNX
from app.zones import ACTIONS, OBJECT_TYPES

log = logging.getLogger("cv")
PALETTE = {"person": (60, 76, 231), "vehicle": (219, 152, 52), "animal": (113, 204, 46), "package": (15, 196, 241)}
MAX_MARKS = 20

SOM_PROMPT = ("You are the vision module of a drone security system. The image is an aerial frame with numbered boxes from an "
              "object detector. For EACH number, say whether the box really contains that object and describe it. Do not invent "
              "objects or numbers that are not drawn. Return JSON: {{\"description\": \"<one factual sentence, <= 30 words, about the "
              "whole scene>\", \"marks\": [{{\"mark\": int, \"keep\": bool, \"type\": one of {types}, \"subtype\": str|null, "
              "\"color\": str|null, \"make\": str|null, \"model\": str|null, \"action\": one of {actions}|null}}]}}. "
              "Use make/model only when clearly readable from the image; otherwise null.\nDetector boxes: {boxes}")


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"1 {word}"
    irregular = {"person": "people", "bus": "buses", "sheep": "sheep"}
    return f"{n} {irregular.get(word, word + 's')}"


def describe_objects(objects: list[dict], light: str) -> str:
    """'Day aerial view: 3 cars (2 white, 1 red), 1 truck moving and 2 people.' (deterministic, from the boxes)."""
    if not objects:
        return f"{light.capitalize()} camera view: nothing detected."
    groups: dict[str, list[dict]] = {}
    for o in objects:
        groups.setdefault(o.get("subtype") or o["type"], []).append(o)
    parts = []
    for name, objs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        txt = _plural(len(objs), name)
        cols = Counter(o["color"] for o in objs if o.get("color"))
        if cols:
            txt += " (" + ", ".join(f"{n} {c}" for c, n in cols.most_common(3)) + ")"
        acts = Counter(o["action"] for o in objs if o.get("action"))
        if acts:
            txt += " " + ", ".join(f"{n} {a}" if len(objs) > 1 else a for a, n in acts.most_common(2))
        parts.append(txt)
    body = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    return f"{light.capitalize()} camera view: {body}."


def draw_marks(img: np.ndarray, objects: list[dict], labels: bool = True) -> np.ndarray:
    """Boxes (+ number or label) drawn on a copy of the frame. Used for the VLM prompt and for annotated exports."""
    out = img.copy()
    h, w = out.shape[:2]
    th = max(1, round(w / 640))
    for o in objects:
        if not o.get("bbox"):
            continue
        x1, y1, x2, y2 = (int(o["bbox"][0] * w), int(o["bbox"][1] * h), int(o["bbox"][2] * w), int(o["bbox"][3] * h))
        col = PALETTE.get(o["type"], (200, 200, 200))
        cv2.rectangle(out, (x1, y1), (x2, y2), col, th + 1, cv2.LINE_AA)
        if labels:
            tag = str(o["mark"]) if labels == "marks" else f"{o.get('color') or ''} {o.get('subtype') or o['type']} {o['confidence']:.2f}".strip()
            fs = 0.45 * th
            (tw, tht), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
            cv2.rectangle(out, (x1, max(0, y1 - tht - 6)), (x1 + tw + 6, y1), col, -1)
            cv2.putText(out, tag, (x1 + 3, y1 - 4), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), 1, cv2.LINE_AA)
    return out


class DroneCVDescriber:
    def __init__(self, weights: Optional[str] = None, enrich: Optional[bool] = None, tiles: Optional[str] = None,
                 conf: Optional[float] = None) -> None:
        self.conf_day = conf if conf is not None else settings.det_conf
        self.conf_night = min(self.conf_day, settings.det_conf_night)
        model = YoloONNX(weights or settings.detector_weights, conf=self.conf_night)   # filter per frame below
        self.detector = TiledDetector(model, tiles=tiles or settings.det_tiles, tile=settings.det_tile_size)
        if enrich is None:
            enrich = settings.det_enrich == "on" or (settings.det_enrich == "auto" and settings.vlm_enabled)
        self.enrich = bool(enrich)
        self.name = f"{model.name}+tiles" + (f"+{settings.llm_provider_resolved}-marks" if self.enrich else "")

    # ------------------------------------------------------------------ detection
    def detect_objects(self, img: np.ndarray, light: Optional[str] = None) -> list[dict]:
        h, w = img.shape[:2]
        light = light or lighting(img)
        thr = self.conf_night if light == "night" else self.conf_day      # low light lowers every score: adapt the cut-off
        mono = is_monochrome(img)                                          # IR night footage: colours are meaningless
        objs = []
        for d in sorted(self.detector.detect(img), key=lambda d: -d.conf):
            if d.conf < thr:
                continue
            otype, sub = COCO_MAP[d.cls]
            color = None
            if otype == "vehicle" and not mono:
                color, _ = dominant_color(img, (d.x1, d.y1, d.x2, d.y2))
            objs.append({"type": otype, "subtype": sub, "color": color, "make": None, "model": None, "action": None, "count": 1,
                         "confidence": round(d.conf, 3), "det_label": COCO_NAMES[d.cls],
                         "bbox": [round(d.x1 / w, 4), round(d.y1 / h, 4), round(d.x2 / w, 4), round(d.y2 / h, 4)], "source": "yolo"})
        for i, o in enumerate(objs, 1):
            o["mark"] = i
        return objs

    # ------------------------------------------------------------------ VLM set-of-marks
    def _enrich(self, img: np.ndarray, objs: list[dict]) -> Optional[str]:
        from app.llm import vision_json
        marked = objs[:MAX_MARKS]
        boxes = "; ".join(f"#{o['mark']} {o['det_label']} ({o['confidence']:.2f})" for o in marked)
        ok, buf = cv2.imencode(".jpg", draw_marks(img, marked, labels="marks"), [cv2.IMWRITE_JPEG_QUALITY, 85])
        data = vision_json(SOM_PROMPT.format(types=OBJECT_TYPES, actions=ACTIONS, boxes=boxes), buf.tobytes()) if ok else None
        if not data:
            return None
        by_mark = {o["mark"]: o for o in marked}
        for m in data.get("marks", []) or []:
            o = by_mark.get(m.get("mark"))
            if o is None:
                continue
            if m.get("keep") is False:
                o["rejected"] = True
                continue
            if m.get("type") in OBJECT_TYPES:
                o["type"] = m["type"]
            for k in ("subtype", "color", "make", "model"):
                if m.get(k):
                    o[k] = str(m[k]).lower() if k in ("color", "subtype") else str(m[k])
            if m.get("action") in ACTIONS:
                o["action"], o["action_source"] = m["action"], "vlm"
            o["source"] = "yolo+vlm"
        objs[:] = [o for o in objs if not o.get("rejected")]
        return data.get("description") or None

    # ------------------------------------------------------------------ describer interface
    def describe(self, img_bgr: np.ndarray, key: str = "") -> dict:
        light = lighting(img_bgr)
        objs = self.detect_objects(img_bgr, light)
        vlm_desc = self._enrich(img_bgr, objs) if (self.enrich and objs) else None
        return {"description": vlm_desc or describe_objects(objs, light), "objects": objs,
                "scene": {"lighting": light, "notable": None},
                "detector": {**self.detector.last_stats, "model": self.name, "templated": vlm_desc is None,
                             "conf_threshold": self.conf_night if light == "night" else self.conf_day,
                             "frame_wh": [int(img_bgr.shape[1]), int(img_bgr.shape[0])]}}


def postprocess(motion, img: Optional[np.ndarray], intent: dict) -> dict:
    """Stateful step for detector output (ordered consumer): ego-motion box tracking -> actions -> refreshed description."""
    objs = intent.get("objects") or []
    if motion is None or img is None or not any(o.get("bbox") for o in objs):
        return intent
    import copy
    intent = copy.deepcopy(intent)                 # cached intents are shared between frames with the same hash
    for o in intent["objects"]:
        if o.get("action_source") != "vlm":
            o["action"] = None
    intent["motion"] = motion.update(img, intent["objects"])
    if (intent.get("detector") or {}).get("templated"):
        intent["description"] = describe_objects(intent["objects"], (intent.get("scene") or {}).get("lighting", "day"))
    return intent
