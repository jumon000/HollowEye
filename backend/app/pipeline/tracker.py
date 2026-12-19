"""Cross-frame memory: re-identification, visits, dwell time. Serialisable for backtest sandboxes."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional

from app.config import settings
from app.models import EventDraft, TrackView
from app.zones import ADJACENT, RESTRICTED_ZONES

ID_FIELDS = ("color", "make", "model")


def local(ts: datetime) -> datetime:
    return ts.astimezone(settings.tz)


def is_night(ts: datetime) -> bool:
    h = local(ts).hour
    return h >= settings.night_start or h < settings.night_end


@dataclass
class Track:
    track_id: str
    object_type: str
    subtype: Optional[str]
    attrs: dict
    first_seen: datetime
    last_seen: datetime
    zone: str
    zone_enter_ts: datetime
    visits_today: int = 1
    last_visit_start: Optional[datetime] = None
    frames_seen: int = 1
    action: Optional[str] = None
    last_hint: Optional[str] = None
    last_bbox: Optional[list] = None

    @property
    def signature(self) -> str:
        parts = [self.object_type, self.subtype, *(self.attrs.get(k) for k in ID_FIELDS)]
        return "|".join(str(p) for p in parts if p)

    @property
    def strong(self) -> bool:
        """Strong signature = >= 2 identifying attributes (e.g. blue + Ford + F150): safe to re-ID across hours."""
        return sum(1 for k in ID_FIELDS if self.attrs.get(k)) >= 2

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("first_seen", "last_seen", "zone_enter_ts", "last_visit_start"):
            d[k] = d[k].isoformat() if d[k] else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Track":
        d = dict(d)
        for k in ("first_seen", "last_seen", "zone_enter_ts", "last_visit_start"):
            d[k] = datetime.fromisoformat(d[k]) if d[k] else None
        return cls(**d)


def _compatible(t: Track, ev: EventDraft) -> bool:
    if t.object_type != ev.object_type:
        return False
    if t.subtype and ev.subtype and t.subtype != ev.subtype:
        return False
    if t.object_type == "person" and (t.subtype == "child") != (ev.subtype == "child"):
        return False                          # a child is never merged with an adult (or an unspecified person)
    for k in ID_FIELDS:                       # no conflicting non-null field
        a, b = t.attrs.get(k), ev.attrs.get(k)
        if a and b and a != b:
            return False
    return True


def _same_spot(a: Optional[list], b: Optional[list]) -> bool:
    """The box tracker dropped the object and gave it a new id: it is the same one if it reappears where it was last seen."""
    if not a or not b:
        return False
    dist = ((a[0] + a[2] - b[0] - b[2]) ** 2 + (a[1] + a[3] - b[1] - b[3]) ** 2) ** 0.5 / 2
    size = max(((a[2] - a[0]) ** 2 + (a[3] - a[1]) ** 2) ** 0.5, ((b[2] - b[0]) ** 2 + (b[3] - b[1]) ** 2) ** 0.5)
    return dist <= size


class Tracker:
    def __init__(self) -> None:
        self.tracks: dict[str, Track] = {}
        self._counter = 0
        self.hints: dict[str, str] = {}          # detector box-track id -> track id

    def _new_id(self, ev: EventDraft) -> str:
        self._counter += 1
        return f"{ev.object_type[:3].upper()}-{self._counter:03d}"

    def update(self, ev: EventDraft, exclude: set[str] | None = None) -> Track:
        """Match ev to an existing track or open a new one. `exclude` = tracks already used by this frame."""
        exclude = exclude or set()
        best: Optional[Track] = None
        hinted = self.tracks.get(self.hints.get(ev.hint or "", ""))
        if hinted is not None and hinted.track_id not in exclude and hinted.object_type == ev.object_type:
            best = hinted                         # the box tracker already followed this object frame-to-frame
        for t in ([] if best is not None else self.tracks.values()):
            if t.track_id in exclude or not _compatible(t, ev):
                continue
            gap = (ev.ts - t.last_seen).total_seconds()
            if gap < 0:
                continue
            # a NEW box track next to a recently box-tracked object is a different object (the box tracker would have
            # linked it otherwise); re-ID across a longer gap (the drone came back later) is still allowed
            if ev.hint and t.last_hint and t.last_hint != ev.hint and gap <= settings.hint_window_s and not _same_spot(t.last_bbox, ev.bbox):
                continue
            strong = t.strong and sum(1 for k in ID_FIELDS if ev.attrs.get(k)) >= 2
            window = settings.reid_window_s if strong else settings.track_gap_s
            if gap > window:
                continue
            # attribute-less people: must be same or adjacent zone
            if not strong and ev.zone != t.zone and ev.zone not in ADJACENT.get(t.zone, set()):
                continue
            if best is None or t.last_seen > best.last_seen:
                best = t
        if best is None:
            t = Track(track_id=self._new_id(ev), object_type=ev.object_type, subtype=ev.subtype,
                      attrs={k: v for k, v in ev.attrs.items() if k in ID_FIELDS},
                      first_seen=ev.ts, last_seen=ev.ts, zone=ev.zone, zone_enter_ts=ev.ts, visits_today=1,
                      last_visit_start=ev.ts, action=ev.action, last_hint=ev.hint, last_bbox=ev.bbox)
            self.tracks[t.track_id] = t
            ev.track_id = t.track_id
            if ev.hint:
                self.hints[ev.hint] = t.track_id
            return t
        t = best
        gap = (ev.ts - t.last_seen).total_seconds()
        new_day = local(ev.ts).date() != local(t.last_visit_start or t.last_seen).date()
        new_visit = gap > settings.visit_gap_s and not (ev.action == "exiting" and t.action not in (None, "exiting"))   # leaving ends a visit; it never starts one
        if new_day:                              # visits_today resets at property-local midnight ...
            t.visits_today, t.last_visit_start = 1, ev.ts
        elif new_visit:
            t.visits_today, t.last_visit_start = t.visits_today + 1, ev.ts
        if new_visit:                            # ... but dwell only restarts on a real new visit
            t.zone_enter_ts = ev.ts
        if ev.zone != t.zone:
            t.zone, t.zone_enter_ts = ev.zone, ev.ts
        for k in ID_FIELDS:                    # learn attributes seen later
            if ev.attrs.get(k) and not t.attrs.get(k):
                t.attrs[k] = ev.attrs[k]
        if ev.subtype and not t.subtype:
            t.subtype = ev.subtype
        t.last_seen, t.frames_seen, t.action = ev.ts, t.frames_seen + 1, ev.action or t.action
        t.last_bbox = ev.bbox or t.last_bbox
        ev.track_id = t.track_id
        if ev.hint:
            t.last_hint = ev.hint
            self.hints[ev.hint] = t.track_id
        return t

    def view(self, track: Track, ts: datetime, action: Optional[str] = None) -> TrackView:
        return TrackView(track_id=track.track_id, object_type=track.object_type, zone=track.zone,
                         action=action or track.action, attrs=dict(track.attrs, subtype=track.subtype),
                         dwell_seconds=(ts - track.zone_enter_ts).total_seconds(), visits_today=track.visits_today,
                         seconds_since_first_seen=(ts - track.first_seen).total_seconds(), is_night=is_night(ts),
                         zone_is_restricted=track.zone in RESTRICTED_ZONES, hour=local(ts).hour)

    def to_dict(self) -> dict:
        return {"counter": self._counter, "tracks": {k: t.to_dict() for k, t in self.tracks.items()}, "hints": dict(self.hints)}

    @classmethod
    def from_dict(cls, d: dict) -> "Tracker":
        tr = cls()
        tr._counter = d["counter"]
        tr.tracks = {k: Track.from_dict(v) for k, v in d["tracks"].items()}
        tr.hints = dict(d.get("hints", {}))
        return tr
