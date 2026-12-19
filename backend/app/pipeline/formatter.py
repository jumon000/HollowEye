from __future__ import annotations
from datetime import datetime
from app.models import EventDraft, TrackView
from app.pipeline.tracker import local
from app.zones import zone_h


def hhmm(ts: datetime) -> str:
    return local(ts).strftime("%H:%M")


def object_h(attrs: dict, subtype: str | None, object_type: str) -> str:
    """'Blue Ford F150' / 'Person' / 'Red sedan' ..."""
    parts = [attrs.get("color"), attrs.get("make"), attrs.get("model")]
    if not attrs.get("model"):
        parts.append(subtype or object_type)
    text = " ".join(str(p) for p in parts if p)
    return text[:1].upper() + text[1:]


def log_line(ev: EventDraft) -> str:
    """'Blue Ford F150 spotted at basement, 12:00.'"""
    return f"{object_h(ev.attrs, ev.subtype, ev.object_type)} spotted at {zone_h(ev.zone)}, {hhmm(ev.ts)}."


def render(template: str, ev: EventDraft, view: TrackView) -> str:
    return template.format(
        object_h=object_h(ev.attrs, ev.subtype, ev.object_type), zone_h=zone_h(ev.zone), time=hhmm(ev.ts),
        visits_today=view.visits_today, dwell_min=int(view.dwell_seconds // 60))
