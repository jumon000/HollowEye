from conftest import run, alerts_of, frames
from app.models import Frame
from app.pipeline.extractor import extract


def test_climbing_is_critical():
    _, res = run("2026-12-18T02:00:00 | boundary_north | person climbing the fence")
    a = alerts_of(res, "wall_climbing")
    assert len(a) == 1 and a[0].severity == "critical" and a[0].message == "Person climbing at boundary north, 02:00."


def test_burst_of_five_people_is_not_a_flood():
    _, res = run("2026-12-18T02:10:00 | main_gate | 5 people standing at main gate", "2026-12-18T02:11:00 | main_gate | 5 people standing at main gate")
    a = alerts_of(res, "night_person_gate")
    assert len(a) == 5                                   # one per track, none repeated on the second frame
    assert len({x.track_id for x in a}) == 5


def test_malformed_lines_skipped():
    fr = frames("not a frame", "2026-12-18T02:00:00 | nowhere | person standing", "2026-12-18T02:00:00 | terrace | ", "bad-time | terrace | person standing",
                "2026-12-18T02:00:00 | terrace | person standing")
    assert len(fr) == 1


def test_vlm_json_missing_fields_skipped_pipeline_continues():
    f = Frame(video_id="v", seq=0, ts="2026-12-17T12:00:00+05:30", zone="terrace", description="x",
              vlm_json={"objects": ["junk", {"type": "person"}, {"type": "vehicle", "confidence": 0.1}, {"bogus": True}]})
    ev = extract(f)
    assert [e.object_type for e in ev] == ["person", "other"]      # junk and the low-confidence object are dropped


def test_out_of_order_timestamps_sorted():
    fr = frames("2026-12-18T02:05:00 | terrace | animal standing", "2026-12-18T02:00:00 | terrace | person standing")
    assert [f.ts.minute for f in fr] == [0, 5] and [f.seq for f in fr] == [0, 1]


def test_pipeline_survives_a_bad_frame():
    from app.pipeline.rules.engine import RuleEngine
    from app.pipeline.runner import Pipeline
    from app.seed import default_rules
    good = frames("2026-12-17T12:00:00 | terrace | person standing")[0]
    bad = Frame(video_id="v", seq=9, ts="2026-12-17T12:01:00+05:30", zone="terrace", description="x", vlm_json={"objects": [{"type": "person", "count": "many"}]})
    res = Pipeline(RuleEngine(default_rules()), escalate_enabled=False).run([good, bad, good])
    assert len(res) == 3
