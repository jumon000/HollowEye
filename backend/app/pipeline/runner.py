"""Orchestrates one frame through extractor -> tracker -> rule engine -> anomaly -> escalation -> store."""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Optional

from app.models import AlertDraft, EventDraft, Frame
from app.pipeline import extractor
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.escalation import _heuristic, escalate
from app.pipeline.formatter import hhmm, log_line, object_h
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.tracker import Tracker
from app.zones import zone_h

log = logging.getLogger("runner")


@dataclass
class FrameResult:
    frame: Frame
    events: list[EventDraft] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    alerts: list[AlertDraft] = field(default_factory=list)


class Pipeline:
    """store=None -> dry run (backtests / replay sandboxes write nothing)."""

    def __init__(self, engine: RuleEngine, store=None, anomaly: Optional[AnomalyScorer] = None, escalate_enabled: bool = True) -> None:
        self.engine, self.store, self.anomaly = engine, store, anomaly
        self.tracker = Tracker()
        self.escalate_enabled = escalate_enabled
        self.recent: list[str] = []
        self._esc_cache: dict[tuple, tuple] = {}
        self._hist: dict[str, list[dict]] = {}
        self._anomaly_last: dict[str, object] = {}
        self.n_events = self.n_escalated = self.n_frames = self.n_alerts = 0

    def process_frame(self, frame: Frame) -> FrameResult:
        res = FrameResult(frame=frame)
        self.n_frames += 1
        try:
            if self.store is not None and frame.frame_id is None:
                frame.frame_id = self.store.insert_frame(frame)
            events = extractor.extract(frame)
            used: set[str] = set()
            for ev in events:
                track = self.tracker.update(ev, exclude=used)
                used.add(track.track_id)
                view = self.tracker.view(track, ev.ts, ev.action)
                self.n_events += 1
                res.events.append(ev)
                line = log_line(ev)
                res.logs.append(line)
                self.recent.append(line)
                self._hist.setdefault(track.track_id, []).append({"ts": hhmm(ev.ts), "zone": ev.zone, "action": ev.action})
                drafts = self.engine.process(ev, view)
                score = None
                if self.anomaly is not None:
                    flagged, r = self.anomaly.is_anomalous(ev)
                    last_a = self._anomaly_last.get(track.track_id)
                    if flagged and last_a is not None and (ev.ts - last_a).total_seconds() < 1800:
                        flagged = False          # same track already flagged recently: no repeat alert
                    if flagged:
                        self._anomaly_last[track.track_id] = ev.ts
                        score = r
                        drafts.append(AlertDraft(ts=ev.ts, kind="anomaly", severity="medium", track_id=track.track_id,
                                                 frame_id=ev.frame_id, zone=ev.zone,
                                                 message=f"Unusual {object_h(ev.attrs, ev.subtype, ev.object_type).lower()} at {zone_h(ev.zone)}, {hhmm(ev.ts)}.",
                                                 recommendation="Review the feed; this is rare for this zone and hour."))
                for d in drafts:
                    if d.kind != "anomaly" and d.severity in ("high", "critical"):
                        # rule alerts are already explained by their rule: transparent reasoning, NO LLM call
                        out = _heuristic(ev, view, self._hist.get(track.track_id, []), None, d)
                        d.reasoning, d.reasoning_source = out["reasoning"], "rule"
                    if self.escalate_enabled and d.kind == "anomaly":     # ONLY events no rule covers go to the LLM
                        ckey = (frame.video_id, frame.seq, d.rule_id or d.kind)   # one judgement per rule per frame (bursts)
                        if ckey not in self._esc_cache:
                            hist = self._hist.get(track.track_id, [])
                            self._esc_cache[ckey] = escalate(ev, view, hist, self.recent, score if d.kind == "anomaly" else None, d)
                            self.n_escalated += 1
                        out, src = self._esc_cache[ckey]
                        d.reasoning, d.reasoning_source = out["reasoning"], src
                        d.recommendation = out.get("recommendation") or d.recommendation
                        if d.kind == "anomaly":
                            if out.get("is_threat"):
                                d.severity = out.get("severity", "high") if out.get("severity") in ("low", "medium", "high", "critical") else "high"
                            else:
                                d.severity, d.is_info = "low", True    # visible but not noisy
                    res.alerts.append(d)
                if self.store is not None:
                    self.store.insert_event(ev)
            res.alerts.extend(self.engine.tick(frame.ts))
            self.n_alerts += len(res.alerts)
            if self.store is not None:
                for a in res.alerts:
                    self.store.insert_alert(a, frame.video_id)
                self.store.commit()
        except Exception:                      # one bad frame must not kill the stream
            log.exception("frame %s/%s failed; skipped", frame.video_id, frame.seq)
            if self.store is not None:
                self.store.rollback()
        return res

    def run(self, frames: list[Frame]) -> list[FrameResult]:
        return [self.process_frame(f) for f in sorted(frames, key=lambda f: f.ts)]

    def metrics(self) -> dict:
        e = max(self.engine.events_seen, 1)
        return {"frames": self.n_frames, "events": self.n_events, "alerts": self.n_alerts,
                "tracks": len(self.tracker.tracks), "escalation_calls": self.n_escalated,
                "escalation_ratio": round(self.n_escalated / max(self.n_events, 1), 3),
                "avg_rules_checked": round(self.engine.candidates_checked / e, 2), "total_rules": self.engine.total_rules}
