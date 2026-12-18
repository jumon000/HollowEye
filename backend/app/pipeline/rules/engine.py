"""Indexed rule matching + cooldown + deadline heap for absence rules."""
from __future__ import annotations
import heapq
from datetime import datetime, timedelta
from typing import Optional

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
