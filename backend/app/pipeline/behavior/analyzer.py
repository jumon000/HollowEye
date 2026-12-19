"""Per-track behaviour: crossing / walking / stationary / patrolling_candidate / parked_candidate / unknown.
These describe movement. They are not identity claims and not proof of intent."""
from __future__ import annotations
from typing import Optional

from app.config import settings
from app.models import EventDraft
from app.pipeline.behavior.patrol import route_match
from app.pipeline.behavior.state import BehaviorState


class BehaviorAnalyzer:
    def __init__(self, routes: Optional[list[list[str]]] = None) -> None:
        self.states: dict[str, BehaviorState] = {}
        self.routes = routes or []

    def update(self, key: str, ev: EventDraft) -> BehaviorState:
        s = self.states.get(key)
        if s is None:
            s = BehaviorState(track_key=key, object_type=ev.object_type, zone=ev.zone, zone_entered_at=ev.ts, first_seen_at=ev.ts,
                              last_seen_at=ev.ts, zones=[ev.zone], tracked_by_detector=ev.bbox is not None)
            if ev.disp is not None:
                s.disps.append((ev.disp[0], ev.disp[1]))
            if ev.confidence is not None:
                s.confidences.append(ev.confidence)
            self.states[key] = s
        else:
            s.tracked_by_detector = s.tracked_by_detector or ev.bbox is not None
            s.observe(ev.ts, ev.zone, ev.disp, ev.confidence, max(settings.track_lost_grace_s, 1))
        s.movement()
        label = self.label(s, ev)
        if label != s.behavior_label:
            s.behavior_label, s.behavior_since = label, ev.ts
        return s

    def patrol_match(self, s: BehaviorState) -> bool:
        return s.object_type == "person" and any(route_match(s.zones, r) for r in self.routes)

    def label(self, s: BehaviorState, ev: EventDraft) -> str:
        if self.patrol_match(s):
            return "patrolling_candidate"
        if s.movement_score is None or len(s.disps) < 2:
            return "parked_candidate" if s.object_type == "vehicle" and ev.action == "parked" else "unknown"
        if s.movement_score <= settings.stationary_score:
            return "parked_candidate" if s.object_type == "vehicle" else "stationary"
        if s.straightness >= settings.crossing_straightness and s.movement_distance >= settings.crossing_distance:
            return "crossing"
        return "walking" if s.object_type == "person" else "unknown"


def activity_label(behavior: str, object_type: str, dwell_s: float, coverage: Optional[float], restricted: bool, authorised: bool) -> str:
    if authorised:
        return "authorized_patrol"
    if restricted and object_type == "person":
        return "restricted_zone_presence"
    if coverage is not None and coverage < 0.5:
        return "insufficient_tracking_confidence"
    if behavior == "crossing":
        return "normal_crossing"
    if object_type == "person" and dwell_s >= 300:
        return "potential_loitering"
    return "unknown_activity"


def describe(activity: str, zone: str, dwell_s: float, role: Optional[str] = None) -> str:
    """Neutral, evidence-based wording: an unverified person is never called an intruder or a threat here."""
    z = zone.replace("_", " ")
    return {"authorized_patrol": f"Verified {(role or 'staff').replace('_', ' ')} observed at {z}.",
            "restricted_zone_presence": f"Unverified person in restricted area {z}; review required.",
            "insufficient_tracking_confidence": f"Activity at {z}: tracking confidence limited; review required.",
            "normal_crossing": f"Crossed the {z} zone; no loitering condition met.",
            "potential_loitering": f"Unverified person remaining at {z} for {int(dwell_s // 60)} min.",
            }.get(activity, f"Activity at {z}.")
