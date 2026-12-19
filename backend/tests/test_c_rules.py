from datetime import datetime, timedelta
from conftest import run, alerts_of
from app.config import settings
from app.models import EventDraft
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.rules.schema import Rule
from app.seed import default_rules


def test_midnight_alert_raised():
    _, res = run("2026-12-18T00:01:00 | main_gate | person standing at main gate")
    a = alerts_of(res, "night_person_gate")
    assert len(a) == 1 and a[0].message == "Person at main gate at night, 00:01." and a[0].severity == "high"


def test_no_night_alert_at_noon():
    _, res = run("2026-12-17T12:00:00 | main_gate | person standing at main gate")
    assert alerts_of(res) == []


def test_loitering_after_5_min_and_not_at_4():
    _, r5 = run("2026-12-17T12:00:00 | main_gate | person standing", "2026-12-17T12:05:00 | main_gate | person standing")
    _, r4 = run("2026-12-17T12:00:00 | main_gate | person standing", "2026-12-17T12:04:00 | main_gate | person standing")
    assert [a.message for a in alerts_of(r5, "loitering")] == ["Person loitering at main gate, 12:05."]
    assert alerts_of(r4, "loitering") == []


def test_repeat_vehicle_third_visit():
    _, res = run("2026-12-17T09:00:00 | driveway | grey Honda Civic car entering", "2026-12-17T10:00:00 | driveway | grey Honda Civic car entering",
                 "2026-12-17T11:00:00 | driveway | grey Honda Civic car entering")
    a = alerts_of(res, "repeat_vehicle")
    assert len(a) == 1 and "3 times" in a[0].message


def test_cooldown_single_alert():
    lines = [f"2026-12-17T12:{m:02d}:00 | main_gate | person standing" for m in range(0, 20)]
    _, res = run(*lines)
    assert len(alerts_of(res, "loitering")) == 1            # 20 frames, one track, one alert
    night = [f"2026-12-18T00:{m:02d}:00 | main_gate | person standing" for m in range(0, 9)]
    _, res = run(*night)
    assert len(alerts_of(res, "night_person_gate")) == 1


def test_restricted_zone_people_but_not_staff():
    _, res = run("2026-12-17T14:00:00 | utility | man walking", "2026-12-17T14:05:00 | boundary_south | person standing",
                 "2026-12-17T15:00:00 | terrace | worker standing at the terrace", "2026-12-17T15:10:00 | boundary_north | guard walking")
    assert len(alerts_of(res, "restricted_zone_intrusion")) == 2           # maintenance worker and guard are allowed


def test_absence_rule_deadline():
    rule = Rule(id="guard_absent", on={"object_type": "person", "zone": "main_gate"}, type="absence", expect_within_s=600,
                message="No one at {zone_h} for 10 min, {time}.", severity="medium")
    pipe, _ = run("2026-12-17T12:00:00 | main_gate | person standing", rules=[rule])
    t0 = datetime.fromisoformat("2026-12-17T12:00:00").replace(tzinfo=settings.tz)
    assert pipe.engine.tick(t0 + timedelta(minutes=5)) == []
    fired = pipe.engine.tick(t0 + timedelta(minutes=11))
    assert len(fired) == 1 and fired[0].message == "No one at main gate for 10 min, 12:10."
    assert pipe.engine.tick(t0 + timedelta(minutes=30)) == []          # fires once until re-armed


def test_rule_index_candidates():
    pipe, _ = run("2026-12-17T12:00:00 | basement | blue Ford F150 truck parked")
    assert pipe.engine.total_rules == 15
    assert pipe.engine.candidates_checked <= 3                         # not 15: only the matching buckets are looked at


def test_hot_add_and_disable():
    rules = default_rules()
    eng = RuleEngine(rules)
    from conftest import frames
    from app.pipeline.runner import Pipeline
    new = Rule(id="dog_garage", on={"object_type": "animal", "zone": "basement"}, message="Dog at {zone_h}, {time}.", severity="low", cooldown_s=60)
    pipe = Pipeline(eng, escalate_enabled=False)
    assert alerts_of(pipe.run(frames("2026-12-17T12:00:00 | basement | dog walking"))) == []
    eng.add_rule(new)
    assert len(alerts_of(pipe.run(frames("2026-12-17T12:10:00 | basement | dog walking")))) == 1
    eng.remove_rule("dog_garage")
    assert alerts_of(pipe.run(frames("2026-12-17T13:10:00 | basement | dog walking"))) == []
