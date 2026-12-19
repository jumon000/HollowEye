"""Bounding boxes in the shape the dashboard draws: [{bbox:[x1,y1,x2,y2] normalised, label, type, conf, track}]."""
from __future__ import annotations
import json


def frame_boxes(vlm_json) -> list[dict]:
    if isinstance(vlm_json, str):
        try:
            vlm_json = json.loads(vlm_json)
        except ValueError:
            return []
    out = []
    for o in (vlm_json or {}).get("objects", []) or []:
        if not o.get("bbox"):
            continue
        name = " ".join(x for x in [o.get("color"), o.get("make"), o.get("model") or o.get("subtype") or o.get("type")] if x)
        out.append({"bbox": o["bbox"], "label": f"{name} {float(o.get('confidence', 0)):.2f}".strip(), "type": o.get("type"),
                    "conf": o.get("confidence"), "track": o.get("box_track"), "action": o.get("action")})
    return out


def event_box(row: dict) -> list[dict]:
    """The one box of an event row (events store their bbox in attrs) - used to highlight the cited object."""
    a = row.get("attrs") or {}
    if isinstance(a, str):
        a = json.loads(a or "{}")
    if not a.get("bbox"):
        return []
    name = " ".join(x for x in [a.get("color"), a.get("make"), a.get("model") or row.get("subtype") or row.get("object_type")] if x)
    return [{"bbox": a["bbox"], "label": name, "type": row.get("object_type"), "track": row.get("track_id"), "hi": True}]
