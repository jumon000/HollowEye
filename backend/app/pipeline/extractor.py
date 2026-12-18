from __future__ import annotations
from app.models import EventDraft, Frame


def extract(frame: Frame) -> list[EventDraft]:
    """frame -> one EventDraft per object (count expanded). Zone + time come from telemetry, not the VLM."""
    drafts: list[EventDraft] = []
    for obj in (frame.vlm_json or {}).get("objects", []) or []:
        try:
            if float(obj.get("confidence", 1.0)) < 0.4:
                continue
            attrs = {k: obj[k] for k in ("color", "make", "model") if obj.get(k)}
            for _ in range(max(1, int(obj.get("count", 1) or 1))):
                drafts.append(EventDraft(ts=frame.ts, frame_id=frame.frame_id, video_id=frame.video_id,
                                         object_type=obj.get("type") or "other", subtype=obj.get("subtype"),
                                         zone=frame.zone, action=obj.get("action"), attrs=dict(attrs)))
        except Exception:   # malformed VLM object: skip, keep pipeline alive
            continue
    return drafts
