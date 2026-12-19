"""CONTEXT_UPDATE_MOT_CONTEXT.md section 12, with fake detector output (no network, no GPU)."""
import asyncio
from datetime import datetime, timedelta

import numpy as np
import pytest

from app.config import settings
from app.models import Frame
from app.pipeline.authorization import AuthorizationService
from app.pipeline.mot.tracker import EgoMotionBackend
from app.pipeline.mot.stream import TrackingStream, merge_tracks
from app.pipeline.rules.compiler import compile_rule
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.rules.schema import Rule
from app.pipeline.runner import Pipeline
from app.seed import default_rules

T0 = datetime(2026, 12, 20, 23, 0, tzinfo=settings.tz)
IMG = np.zeros((360, 640, 3), np.uint8)


def det(x, otype="person", conf=0.9):
    return {"type": otype, "subtype": None, "bbox": [x, 0.4, x + 0.05, 0.6], "confidence": conf}


def vframe(i, objs, zone="driveway", step=10, start=T0):
    return Frame(video_id="v", seq=i, ts=start + timedelta(seconds=i * step), zone=zone, description="x", vlm_json={"objects": objs}, source="video")


def obj(track, x, disp, otype="person", subtype=None):
    return {"type": otype, "subtype": subtype, "bbox": [x, 0.4, x + 0.05, 0.6], "confidence": 0.9, "box_track": track, "disp": disp}


def pipe(auth=None, rules=None):
    return Pipeline(RuleEngine(rules if rules is not None else default_rules()), escalate_enabled=False, auth=auth or AuthorizationService())


def run(p, frames):
    return [a for f in frames for a in p.process_frame(f).alerts]


def test_tracks_persist_and_stay_distinct():
    t = EgoMotionBackend(session_id="s1")
    a = t.update(IMG, [det(0.1), det(0.6), det(0.3, "vehicle")], T0)
    b = t.update(IMG, [det(0.11), det(0.61), det(0.3, "vehicle")], T0 + timedelta(seconds=1))
    assert len({o.tracker_id for o in a}) == 3 and [o.tracker_id for o in a] == [o.tracker_id for o in b]


def test_sessions_do_not_collide_and_reset():
    a, b = EgoMotionBackend(session_id="s1"), EgoMotionBackend(session_id="s2")
    ka, kb = a.update(IMG, [det(0.1)], T0)[0], b.update(IMG, [det(0.1)], T0)[0]
    assert ka.tracker_id == kb.tracker_id and ka.track_key != kb.track_key
    a.reset()
    assert a.active_tracks() == []


def test_lost_track_policy_and_out_of_order():
    t = EgoMotionBackend(session_id="s", lost_grace_s=5)
    t.update(IMG, [det(0.1)], T0)
    t.update(IMG, [], T0 + timedelta(seconds=2))
    assert t.active_tracks()[0].status == "lost"
    t.update(IMG, [], T0 + timedelta(seconds=20))
    assert t.active_tracks() == []
    assert t.update(IMG, [det(0.1)], T0) == [] and t.rejected == 1


def test_crossing_is_not_loitering_but_stationary_is():
    walk, stay = pipe(), pipe()
    crossing = run(walk, [vframe(i, [obj("T1", 0.05 + i * 0.02, [1.2, 0.0])], step=20) for i in range(30)])
    still = run(stay, [vframe(i, [obj("T1", 0.3, [0.01, 0.0])], step=20) for i in range(30)])
    assert not [a for a in crossing if a.rule_id == "loitering"]
    assert [a for a in still if a.rule_id == "loitering"]
    assert next(iter(walk.tracks_context.values()))["behavior"] == "crossing"
    assert next(iter(stay.tracks_context.values()))["activity"] == "potential_loitering"


def test_independent_dwell_and_unique_group_count():
    p = pipe()
    p.process_frame(vframe(0, [obj("T1", 0.1, [0, 0])], step=30))
    for i in (1, 2, 3):
        p.process_frame(vframe(i, [obj("T1", 0.1, [0, 0]), obj("T2", 0.6, [0, 0])], step=30))
    d = sorted(c["dwell_seconds"] for c in p.tracks_context.values())
    assert d == [60, 90] and len(p.tracks_context) == 2


def test_unobserved_time_is_not_confirmed_dwell():
    p = pipe()
    p.process_frame(vframe(0, [obj("T1", 0.1, [0, 0])]))
    p.process_frame(vframe(1, [obj("T1", 0.1, [0, 0])]))
    p.process_frame(vframe(60, [obj("T1", 0.1, [0, 0])]))        # 10 minutes unseen
    st = next(iter(p.behavior.states.values()))
    assert st.observed_s == 10 and st.observation_coverage < 0.1


def test_camera_compensated_movement_drives_the_label():
    p = pipe()                                                    # the box slides across the image (drone moving) but disp is 0
    for i in range(6):
        p.process_frame(vframe(i, [obj("T1", 0.05 + i * 0.1, [0.0, 0.0])]))
    assert next(iter(p.tracks_context.values()))["behavior"] == "stationary"


ROSTER = [{"id": "G-01", "role": "night_guard", "zones": ["boundary_north"], "shifts": [{"start": "22:00", "end": "06:00"}]}]


def scan(zone, at):
    return {"personnel_id": "G-01", "zone": zone, "at": at.isoformat(), "type": "badge_scan"}


@pytest.mark.parametrize("zone,hour,status,allowed", [("boundary_north", 23, "verified", True), ("boundary_north", 12, "expired", True),
                                                      ("utility", 23, "verified", False)])
def test_authorisation_needs_shift_and_zone(zone, hour, status, allowed):
    at = T0.replace(hour=hour)
    r = AuthorizationService(ROSTER, [scan(zone, at)]).evaluate(at, zone, "v", 1)
    assert (r.status, r.allowed_for_zone) == (status, allowed)


def test_verified_guard_is_exempt_uniform_alone_is_not():
    frames = [vframe(0, [obj("T1", 0.3, [0, 0], subtype="guard")], zone="boundary_north")]
    assert any(a.rule_id == "restricted_zone_intrusion" for a in run(pipe(), frames))           # looks like a guard, no evidence
    ok = AuthorizationService(ROSTER, [scan("boundary_north", T0)])
    p = pipe(ok)
    assert not any(a.rule_id == "restricted_zone_intrusion" for a in run(p, frames))
    assert next(iter(p.tracks_context.values()))["activity"] == "authorized_patrol"


def test_ambiguous_evidence_is_unknown_and_wording_is_neutral():
    a = AuthorizationService(ROSTER, [scan("boundary_north", T0)])
    assert a.evaluate(T0, "boundary_north", "v", 2).status == "unknown"                        # two people: whose badge?
    p = pipe()
    run(p, [vframe(0, [obj("T1", 0.3, [0, 0])], zone="utility")])
    note = next(iter(p.tracks_context.values()))["note"].lower()
    assert "unverified" in note and not any(w in note for w in ("criminal", "intruder", "trespass", "threat"))


def test_patrol_route_is_context_not_a_whitelist():
    p = pipe(AuthorizationService(routes=[{"checkpoints": [{"zone": z} for z in ("main_gate", "driveway", "boundary_north")]}]))
    alerts = []
    for i, z in enumerate(["main_gate", "driveway", "boundary_north"]):
        alerts += run(p, [vframe(i, [obj("T1", 0.3, [0.5, 0])], zone=z)])
    c = next(iter(p.tracks_context.values()))
    assert c["patrol_route_match"] and c["authorization"] == "not_verified"
    assert any(a.rule_id == "restricted_zone_intrusion" for a in alerts)


def test_guard_absent_fires_only_while_the_gate_is_watched():
    p = pipe()
    watched = run(p, [vframe(i, [], zone="main_gate", step=300) for i in range(5)])            # 20 min of empty gate
    assert [a.rule_id for a in watched].count("guard_absent_gate") == 1
    away = run(pipe(), [vframe(0, [], zone="main_gate"), vframe(1, [], zone="main_gate", step=3600)])
    assert not away                                                                             # the drone was not looking


def test_guard_sentence_compiles_to_absence_rule():
    out = compile_rule("Alert if no guard is at the main gate for 20 minutes")
    s = out["spec"]
    assert Rule(**s).type == "absence" and s["expect_within_s"] == 1200 and s["on"]["zone"] == "main_gate"


def test_mot_merge_keeps_labels_and_adds_ids():
    s = TrackingStream(lambda img: [det(0.1)], EgoMotionBackend(session_id="s"))
    s.feed(IMG, T0); s.feed(IMG, T0 + timedelta(seconds=1))
    intent = {"objects": [{"type": "person", "make": "x", "bbox": [0.1, 0.4, 0.15, 0.6]}]}
    o = merge_tracks(intent, s.take())["objects"][0]
    assert o["box_track"] and o["make"] == "x"


def test_tracker_failure_does_not_stop_indexing(monkeypatch):
    from app.ingest import clip_pipeline
    from app.ingest.jobs import Job
    from app.ingest.synth import render_clip
    from app.store import Store
    import tempfile

    class Boom:
        def feed(self, *a):
            raise RuntimeError("tracker died")

        def take(self):
            return []
    monkeypatch.setattr(clip_pipeline, "make_tracking_stream", lambda *a: Boom())
    store = Store()
    clip = render_clip(tempfile.mkdtemp() + "/c.mp4")
    stats = asyncio.run(clip_pipeline.ingest_clip_stream(clip, "mf", [("main_gate", 40)], T0, store, default_rules(), Job("mf", "stream", store)))
    assert stats["described"] > 5
