from __future__ import annotations
from app.config import settings
from app.models import EventDraft, Frame


def extract(frame: Frame) -> list[EventDraft]:
    """frame -> one EventDraft per object (count expanded). Zone + time come from telemetry, not the VLM."""
    drafts: list[EventDraft] = []
    for obj in (frame.vlm_json or {}).get("objects", []) or []:
        try:
            if obj.get("tentative"):                       # unconfirmed weak detection (one frame only): draw it, do not log it
                continue
            min_conf = 0.0 if obj.get("bbox") else 0.4     # detector boxes were already thresholded (day/night) by the describer
            if float(obj.get("confidence", 1.0)) < min_conf:
                continue
            attrs = {k: obj[k] for k in ("color", "make", "model") if obj.get(k)}
            hint = f"{frame.video_id}:{obj['box_track']}" if obj.get("box_track") else None
            for _ in range(max(1, int(obj.get("count", 1) or 1))):
                drafts.append(EventDraft(ts=frame.ts, frame_id=frame.frame_id, video_id=frame.video_id,
                                         object_type=obj.get("type") or "other", subtype=obj.get("subtype"),
                                         zone=frame.zone, action=obj.get("action"), attrs=dict(attrs),
                                         hint=hint, bbox=obj.get("bbox"), disp=obj.get("disp"),
                                         confidence=float(obj["confidence"]) if obj.get("confidence") is not None else None))
        except Exception:   # malformed VLM object: skip, keep pipeline alive
            continue
    return drafts
