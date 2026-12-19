from app.lifecycle import RuleManager
from app.pipeline.rules.compiler import compile_rule
from app.pipeline.rules.validator import validate
from app.seed import default_rules


def test_validator_rejects_unknown_zone():
    v = validate({"id": "x", "on": {"object_type": "person", "zone": "moon_base"}, "message": "m"}, default_rules())
    assert not v["valid"] and any("unknown zone" in e for e in v["errors"])


def test_validator_rejects_unknown_field_and_op():
    assert not validate({"id": "x", "on": {"object_type": "person", "zone": "terrace"}, "message": "m", "when": [{"field": "banana", "op": ">", "value": 1}]})["valid"]
    assert not validate({"id": "x", "on": {"object_type": "person", "zone": "terrace"}, "message": "m", "when": [{"field": "dwell_seconds", "op": "~", "value": 1}]})["valid"]


def test_validator_flags_duplicate():
    r = default_rules()[0].model_dump(mode="json")
    r["id"] = "night_person_gate_copy"
    v = validate(r, default_rules())
    assert not v["valid"] and any("duplicate" in e for e in v["errors"])


def test_spec_example_compiles_and_validates():
    out = compile_rule("Alert if any vehicle stays near the basement for more than 20 minutes at night")
    s = out["spec"]
    assert s["on"] == {"object_type": "vehicle", "zone": "basement"} and s["active"] == "22:00-05:00"
    assert {"field": "dwell_seconds", "op": ">=", "value": 1200} in s["when"]
    assert validate(s, [])["valid"]


def test_backtest_dry_run_writes_no_alerts(seeded):
    before = len(seeded.query_alerts(limit=10000))
    mgr = RuleManager(seeded)
    spec = compile_rule("alert when a person is at the basement at night")["spec"]
    mgr.backtest(spec)
    assert len(seeded.query_alerts(limit=10000)) == before


def test_backtest_matches_live(seeded):
    from app.pipeline.rules.backtest import backtest
    from app.pipeline.rules.schema import Rule
    mgr = RuleManager(seeded)
    for rid, vid in [("wall_climbing", "perimeter_breach"), ("night_person_gate", "night_loiter"), ("repeat_vehicle", "repeat_vehicle")]:
        rule = mgr.active[rid]
        bt = backtest(rule, seeded, [vid])
        live = [a for a in seeded.query_alerts(video_id=vid, limit=1000) if a["rule_id"] == rid]
        assert bt["count"] == len(live) > 0
        assert sorted(h["frame_id"] for h in bt["hits"]) == sorted(a["frame_id"] for a in live)


def test_activate_versions_and_hot_loads(seeded):
    mgr = RuleManager(seeded)
    spec = compile_rule("alert if a person stays at the terrace for more than 3 minutes")["spec"]
    a1 = mgr.activate(spec)
    a2 = mgr.activate(spec)
    assert a1["ok"] and a2["ok"] and (a1["version"], a2["version"]) == (1, 2)
    assert mgr.active[spec["id"]].version == 2
    assert [r["status"] for r in seeded.rules() if r["rule_id"] == spec["id"]] == ["active", "disabled"]    # never overwritten
    assert mgr.disable(spec["id"]) and spec["id"] not in mgr.active
