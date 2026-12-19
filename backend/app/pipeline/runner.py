"""Orchestrates one frame through extractor -> tracker -> rule engine -> anomaly -> escalation -> store."""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Optional

from app.models import AlertDraft, EventDraft, Frame
from app.pipeline import extractor
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.authorization import AuthorizationResult, AuthorizationService
from app.pipeline.behavior import BehaviorAnalyzer, activity_label, describe
from app.pipeline.escalation import _heuristic, escalate
from app.pipeline.formatter import hhmm, log_line, object_h
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.tracker import Tracker
from app.zones import RESTRICTED_ZONES
from app.zones import zone_h

log = logging.getLogger("runner")
STAFF = ("guard", "worker", "staff")


@dataclass
class FrameResult:
    frame: Frame
    events: list[EventDraft] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    alerts: list[AlertDraft] = field(default_factory=list)


class Pipeline:
    """store=None -> dry run (backtests / replay sandboxes write nothing)."""

    def __init__(self, engine: RuleEngine, store=None, anomaly: Optional[AnomalyScorer] = None, escalate_enabled: bool = True,
                 auth: Optional[AuthorizationService] = None, session_id: str = "") -> None:
        self.engine, self.store, self.anomaly = engine, store, anomaly
        self.tracker = Tracker()
        self.auth = auth if auth is not None else AuthorizationService.load()
        self.behavior = BehaviorAnalyzer(self.auth.route_zones())
        self.session_id = session_id
        self.tracks_context: dict[str, dict] = {}
        self._pending_obs: list[tuple] = []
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
            video = frame.source == "video"
            people = sum(1 for e in events if e.object_type == "person")
            # a visible "guard" counts as present only in scripted text frames; on real video it takes a verified badge
            here = self.auth.evaluate(frame.ts, frame.zone, frame.video_id, people) if people else AuthorizationResult()
            guard_present = (here.status == "verified") or (not video and any(e.attrs.get("subtype") == "guard" or e.subtype == "guard" for e in events))
            absent_s, absence_alerts = self.engine.observe(frame.zone, frame.ts, guard_present, frame.frame_id)
            for ev in events:
                track = self.tracker.update(ev, exclude=used)
                used.add(track.track_id)
                view = self.tracker.view(track, ev.ts, ev.action)
                key = f"{self.session_id or frame.video_id}:{track.track_id}"
                st = self.behavior.update(key, ev)
                az = here if ev.object_type == "person" else AuthorizationResult()
                conf = list(st.confidences)
                view = view.model_copy(update={
                    "behavior_label": st.behavior_label, "movement_score": st.movement_score, "movement_distance": st.movement_distance,
                    "observation_coverage": st.observation_coverage, "track_confidence": round(sum(conf) / len(conf), 3) if conf else None,
                    "authorization_status": az.status, "authorized_role": az.role, "authorized_for_zone": az.allowed_for_zone,
                    "on_valid_shift": az.valid_at_timestamp, "patrol_route_match": self.behavior.patrol_match(st),
                    "checkpoint_confirmed": az.status == "verified", "people_in_zone": people, "guard_absent_seconds": absent_s})
                if video and ev.subtype in STAFF and az.status != "verified":
                    view.attrs["subtype"] = None          # a uniform or caption never exempts anyone on real footage
                    ev_rule = ev.model_copy(update={"subtype": None})
                else:
                    ev_rule = ev
                authorised = az.status == "verified" and bool(az.allowed_for_zone)
                activity = activity_label(st.behavior_label, ev.object_type, view.dwell_seconds, st.observation_coverage,
                                          ev.zone in RESTRICTED_ZONES, authorised)
                self.tracks_context[key] = {
                    "track_key": key, "video_id": frame.video_id, "track_id": track.track_id, "object_type": ev.object_type,
                    "zone": ev.zone, "behavior": st.behavior_label, "activity": activity, "note": describe(activity, ev.zone, view.dwell_seconds, az.role),
                    "dwell_seconds": int(view.dwell_seconds), "observations": st.observations, "movement_score": st.movement_score,
                    "coverage": st.observation_coverage, "confidence": view.track_confidence, "authorization": az.status,
                    "role": az.role, "evidence": az.evidence, "patrol_route_match": view.patrol_route_match,
                    "first_seen": st.first_seen_at.isoformat(), "last_seen": st.last_seen_at.isoformat()}
                if self.store is not None and ev.bbox:
                    self._pending_obs.append((key, frame.frame_id, ev.ts.isoformat(), str(ev.bbox), ev.confidence, ev.zone))
                self.n_events += 1
                res.events.append(ev)
                line = log_line(ev)
                res.logs.append(line)
                self.recent.append(line)
                self._hist.setdefault(track.track_id, []).append({"ts": hhmm(ev.ts), "zone": ev.zone, "action": ev.action})
                drafts = self.engine.process(ev_rule, view)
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
            res.alerts.extend(absence_alerts)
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
        out = [self.process_frame(f) for f in sorted(frames, key=lambda f: f.ts)]
        self.flush()
        return out

    def flush(self) -> None:
        """Persist track summaries and box observations in one batch (the database may be far away)."""
        if self.store is None or not self.tracks_context:
            return
        self.store.save_tracks(self.session_id or "", list(self.tracks_context.values()), self._pending_obs)
        self._pending_obs = []

    def metrics(self) -> dict:
        e = max(self.engine.events_seen, 1)
        return {"frames": self.n_frames, "events": self.n_events, "alerts": self.n_alerts,
                "tracks": len(self.tracker.tracks), "escalation_calls": self.n_escalated,
                "escalation_ratio": round(self.n_escalated / max(self.n_events, 1), 3),
                "avg_rules_checked": round(self.engine.candidates_checked / e, 2), "total_rules": self.engine.total_rules}
