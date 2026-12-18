"""LLM judgement for the rare, important events. Falls back to a transparent heuristic if no LLM / on failure."""
from __future__ import annotations
import json
from app.llm import generate_json
from app.models import AlertDraft, EventDraft, TrackView
from app.pipeline.formatter import hhmm, object_h
from app.zones import zone_h


def _heuristic(ev: EventDraft, view: TrackView, history: list[dict], anomaly_score: float | None, alert: AlertDraft | None) -> dict:
    obj = object_h(ev.attrs, ev.subtype, ev.object_type).lower()
    bits = []
    if view.is_night: bits.append("it is night time")
    if view.zone_is_restricted: bits.append(f"{zone_h(ev.zone)} is a restricted zone")
    if view.dwell_seconds >= 300: bits.append(f"it has stayed {int(view.dwell_seconds // 60)} min in the zone")
    if view.visits_today >= 2: bits.append(f"it has visited {view.visits_today} times today")
    if anomaly_score is not None: bits.append(f"{ev.object_type} is statistically rare here at this hour (score {anomaly_score:.1f})")
    if ev.action == "climbing": bits.append("climbing is never normal behaviour")
    threat = bool(alert and alert.severity in ("high", "critical")) or (anomaly_score is not None and (view.is_night or view.zone_is_restricted))
    why = ("; ".join(bits) or "no unusual context") + f". Track {view.track_id} has {len(history)} earlier sighting(s)."
    rec = (alert.recommendation if alert and alert.recommendation else
           ("Review the live feed and dispatch a guard to check." if threat else "Log only; no action needed."))
    return {"is_threat": threat, "reasoning": f"{obj.capitalize()} at {zone_h(ev.zone)}: {why}", "recommendation": rec}


def escalate(ev: EventDraft, view: TrackView, history: list[dict], recent: list[str], anomaly_score: float | None,
             alert: AlertDraft | None) -> tuple[dict, str]:
    """-> ({is_threat, reasoning, recommendation}, source) where source is 'llm' or 'heuristic'."""
    prompt = ("You are a property security analyst. Decide if this drone-detected event is a threat.\n"
              f"Event: {object_h(ev.attrs, ev.subtype, ev.object_type)} at {zone_h(ev.zone)} {hhmm(ev.ts)}, action={ev.action}, "
              f"night={view.is_night}, dwell_s={view.dwell_seconds:.0f}, visits_today={view.visits_today}, restricted={view.zone_is_restricted}\n"
              f"Track history (last 10): {json.dumps(history[-10:], default=str)}\nRecent property events: {recent[-20:]}\n"
              'Reply JSON only: {"is_threat": bool, "severity": "low|medium|high|critical", "reasoning": "<=2 sentences", "recommendation": "<one action>"}')
    data = generate_json(prompt)
    if data and {"is_threat", "reasoning", "recommendation"} <= set(data):
        return data, "llm"
    return _heuristic(ev, view, history, anomaly_score, alert), "heuristic"
