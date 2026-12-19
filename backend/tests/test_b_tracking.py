from conftest import run


def tracks(res):
    return [e.track_id for r in res for e in r.events]


def test_same_truck_same_track():
    _, res = run("2026-12-17T10:00:00 | basement | blue Ford F150 truck entering",
                 "2026-12-17T10:03:00 | basement | blue Ford F150 truck parked",
                 "2026-12-17T10:06:00 | basement | blue Ford F150 truck parked")
    assert len(set(tracks(res))) == 1


def test_truck_entered_twice_today():
    pipe, res = run("2026-12-17T10:00:00 | basement | blue Ford F150 truck entering",
                    "2026-12-17T10:05:00 | basement | blue Ford F150 truck parked",
                    "2026-12-17T11:30:00 | basement | blue Ford F150 truck entering")
    assert len(set(tracks(res))) == 1
    assert list(pipe.tracker.tracks.values())[0].visits_today == 2


def test_different_colour_new_track():
    _, res = run("2026-12-17T10:00:00 | basement | blue Ford F150 truck parked",
                 "2026-12-17T10:02:00 | basement | red Ford F150 truck parked")
    assert len(set(tracks(res))) == 2


def test_visits_reset_at_midnight():
    pipe, _ = run("2026-12-17T23:30:00 | basement | blue Ford F150 truck entering",
                  "2026-12-17T23:50:00 | basement | blue Ford F150 truck entering",
                  "2026-12-18T00:30:00 | basement | blue Ford F150 truck entering")
    t = list(pipe.tracker.tracks.values())[0]
    assert t.visits_today == 1                      # a new local day starts the count again


def test_dwell_survives_midnight():
    pipe, res = run("2026-12-17T23:57:00 | main_gate | person standing at main gate",
                    "2026-12-18T00:04:00 | main_gate | person standing at main gate")
    assert any(a.rule_id == "loitering" for r in res for a in r.alerts)   # 7 min dwell across 00:00


def test_tracker_roundtrip():
    from app.pipeline.tracker import Tracker
    pipe, _ = run("2026-12-17T10:00:00 | basement | blue Ford F150 truck entering")
    again = Tracker.from_dict(pipe.tracker.to_dict())
    assert again.to_dict() == pipe.tracker.to_dict()
