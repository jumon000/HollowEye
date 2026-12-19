"""Independent rolling state for one track. Dwell counts only time the object was actually observed."""
from __future__ import annotations
import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class BehaviorState:
    track_key: str
    object_type: str
    zone: str
    zone_entered_at: datetime
    first_seen_at: datetime
    last_seen_at: datetime
    observations: int = 1
    observed_s: float = 0.0
    zones: list[str] = field(default_factory=list)          # visited, in order (patrol matching)
    disps: deque = field(default_factory=lambda: deque(maxlen=60))
    confidences: deque = field(default_factory=lambda: deque(maxlen=60))
    behavior_label: str = "unknown"
    behavior_since: Optional[datetime] = None
    movement_score: Optional[float] = None
    movement_distance: Optional[float] = None
    straightness: Optional[float] = None
    observation_coverage: Optional[float] = None
    tracked_by_detector: bool = False

    def observe(self, ts: datetime, zone: str, disp: Optional[list], conf: Optional[float], grace_s: float) -> None:
        gap = (ts - self.last_seen_at).total_seconds()
        if 0 < gap <= grace_s:
            self.observed_s += gap                           # longer gaps are NOT counted as confirmed dwell
        if zone != self.zone:
            self.zone, self.zone_entered_at, self.observed_s = zone, ts, 0.0
            self.disps.clear()
        if not self.zones or self.zones[-1] != zone:
            self.zones.append(zone)
        self.last_seen_at = max(ts, self.last_seen_at)
        self.observations += 1
        if disp is not None:
            self.disps.append((float(disp[0]), float(disp[1])))
        if conf is not None:
            self.confidences.append(float(conf))
        span = (self.last_seen_at - self.zone_entered_at).total_seconds()
        self.observation_coverage = round(min(1.0, self.observed_s / span), 3) if span > 0 and self.tracked_by_detector else None

    def movement(self) -> None:
        if not self.disps:
            self.movement_score = self.movement_distance = self.straightness = None
            return
        path = sum(math.hypot(x, y) for x, y in self.disps)
        net = math.hypot(sum(x for x, _ in self.disps), sum(y for _, y in self.disps))
        self.movement_score = round(path / len(self.disps), 3)
        self.movement_distance = round(net, 3)
        self.straightness = round(net / path, 3) if path > 1e-9 else 0.0
