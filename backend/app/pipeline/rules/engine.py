"""Indexed rule matching + cooldown + deadline heap for absence rules."""
from __future__ import annotations
import heapq
from datetime import datetime, timedelta
from typing import Optional

from app.config import settings
from app.models import AlertDraft, EventDraft, TrackView
from app.pipeline.formatter import render, hhmm
from app.pipeline.rules.index import RuleIndex
from app.pipeline.rules.schema import Condition, Rule
from app.zones import zone_h


def _value(view: TrackView, field: str):
    if field.startswith("attrs."):
        return view.attrs.get(field.split(".", 1)[1])
    return getattr(view, field)


def _cmp(a, op: str, b) -> bool:
    try:
        if op == "==": return a == b
        if op == "!=": return a != b
        if op == "in": return a in b
        if a is None: return False
        if op == ">": return a > b
        if op == ">=": return a >= b
        if op == "<": return a < b
        if op == "<=": return a <= b
    except TypeError:
        return False
    return False


class RuleEngine:
    def __init__(self, rules: list[Rule] | None = None, dry_run: bool = False) -> None:
        self.index = RuleIndex()
        self.dry_run = dry_run
        self.last_fired: dict[tuple[str, str], datetime] = {}
        self.heap: list[tuple[datetime, str, int]] = []
        self.deadline_token: dict[str, int] = {}
        self._tok = 0
        self.candidates_checked = 0
        self.events_seen = 0
        self.watch: dict[str, tuple[datetime, datetime]] = {}     # zone -> (no guard since, last observed)
        for r in rules or []:
            self.add_rule(r)

    # ---- lifecycle -------------------------------------------------------
    def add_rule(self, rule: Rule) -> None:
        self.index.add(rule)

    def remove_rule(self, rule_id: str) -> None:
        self.index.remove(rule_id)
        self.deadline_token.pop(rule_id, None)

    @property
    def total_rules(self) -> int:
        return len(self.index)

    # ---- matching --------------------------------------------------------
    def process(self, ev: EventDraft, view: TrackView) -> list[AlertDraft]:
        self.events_seen += 1
        out: list[AlertDraft] = []
        cands = self.index.candidates(view.hour, ev.object_type, ev.zone)
        self.candidates_checked += len(cands)
        for r in cands:
            if r.on.subtype and r.on.subtype != ev.subtype:
                continue
            if r.type == "absence" and r.require_observed:
                continue                                # evaluated per frame in observe()
            if r.context.exclude_if == "verified_authorized_guard" and view.authorization_status == "verified" and view.authorized_for_zone:
                continue
            if r.type == "absence":                     # a sighting re-arms the deadline
                self._tok += 1
                self.deadline_token[r.id] = self._tok
                heapq.heappush(self.heap, (ev.ts + timedelta(seconds=r.expect_within_s or 600), r.id, self._tok))
                continue
            if not all(_cmp(_value(view, c.field), c.op, c.value) for c in r.when):
                continue
            key = (r.id, view.track_id)
            last = self.last_fired.get(key)
            if last is not None and (ev.ts - last).total_seconds() < r.cooldown_s:
                continue
            self.last_fired[key] = ev.ts
            sev = r.severity_night if (r.severity_night and view.is_night) else r.severity
            out.append(AlertDraft(ts=ev.ts, rule_id=r.id, rule_version=r.version, kind="rule", severity=sev,
                                  track_id=view.track_id, frame_id=ev.frame_id, zone=ev.zone,
                                  message=render(r.message, ev, view), recommendation=r.recommendation))
        return out

    def observe(self, zone: str, ts: datetime, guard_present: bool, frame_id: Optional[int] = None) -> tuple[float, list[AlertDraft]]:
        """Call once per frame. Returns (seconds this zone has been watched with no guard, absence alerts).
        Only time the drone was looking at the zone counts: a long gap in observation restarts the watch."""
        since, last = self.watch.get(zone, (ts, ts))
        if guard_present or (ts - last).total_seconds() > settings.zone_watch_gap_s:
            since = ts
        self.watch[zone] = (since, ts)
        absent = (ts - since).total_seconds()
        out: list[AlertDraft] = []
        for r in self.index.rules.values():
            if r.type != "absence" or not r.require_observed or zone not in r.zones() or absent < (r.expect_within_s or 600):
                continue
            hour = ts.astimezone(settings.tz).hour
            if hour not in r.hours():
                continue
            key = (r.id, zone)
            fired = self.last_fired.get(key)
            if fired is not None and (ts - fired).total_seconds() < r.cooldown_s:
                continue
            self.last_fired[key] = ts
            night = hour >= settings.night_start or hour < settings.night_end
            msg = r.message.format(object_h="Guard", zone_h=zone_h(zone), time=hhmm(ts), visits_today=0,
                                   dwell_min=int(absent // 60), absent_min=int(absent // 60))
            out.append(AlertDraft(ts=ts, rule_id=r.id, rule_version=r.version, kind="rule", zone=zone, frame_id=frame_id,
                                  severity=r.severity_night if (r.severity_night and night) else r.severity,
                                  message=msg, recommendation=r.recommendation))
        return absent, out

    def tick(self, now: datetime) -> list[AlertDraft]:
        """Fire absence rules whose deadline has passed without a new sighting."""
        out: list[AlertDraft] = []
        while self.heap and self.heap[0][0] <= now:
            deadline, rid, tok = heapq.heappop(self.heap)
            if self.deadline_token.get(rid) != tok or rid not in self.index.rules:
                continue
            r = self.index.rules[rid]
            self.deadline_token.pop(rid, None)
            zone = r.zones()[0]
            msg = r.message.format(object_h=r.on.object_type.capitalize(), zone_h=zone_h(zone if zone != "*" else "property"),
                                   time=hhmm(deadline), visits_today=0, dwell_min=0)
            out.append(AlertDraft(ts=deadline, rule_id=r.id, rule_version=r.version, kind="rule", severity=r.severity,
                                  zone=None if zone == "*" else zone, message=msg, recommendation=r.recommendation))
        return out
